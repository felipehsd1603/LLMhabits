#!/usr/bin/env python3
"""
Coleta o uso do Claude Code a partir das conversas gravadas em ~/.claude/projects
(todos os projetos) e grava o resumo num SQLite local (~/.claude/llmhabits/llmhabits.db).

- respostas: 1 linha por message.id (a mesma resposta aparece em varias linhas do
  .jsonl; fica a ultima). Tokens por tipo e custo USD equivalente de tabela da API.
- ferramentas: 1 linha por tool_use id, com o nome da ferramenta e se deu erro.
- sessoes: projeto, inicio/fim, conta e se rodou em pasta temporaria.

Nao grava conteudo de mensagem nem titulo de conversa. Nada sai da maquina.
Incremental: so rele arquivo cujo tamanho ou data mudou.

  python -I scripts/coletar.py [--quieto] [--raiz DIR] [--db ARQ]
  python -I scripts/coletar.py --rotular PREFIXO_CONTA ROTULO
"""
import argparse
import glob
import json
import os
import sqlite3
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import comum  # noqa: E402

ESQUEMA = """
CREATE TABLE IF NOT EXISTS arquivos (caminho TEXT PRIMARY KEY, tamanho INTEGER, mtime REAL);
CREATE TABLE IF NOT EXISTS respostas (
  id TEXT PRIMARY KEY, projeto TEXT, sessao TEXT, agente TEXT, modelo TEXT, ts TEXT,
  entrada INTEGER, cache_5m INTEGER, cache_1h INTEGER, cache_leitura INTEGER, saida INTEGER,
  custo_usd REAL, sem_preco INTEGER);
CREATE TABLE IF NOT EXISTS ferramentas (
  id TEXT PRIMARY KEY, projeto TEXT, sessao TEXT, agente TEXT, ferramenta TEXT,
  erro INTEGER DEFAULT 0, ts TEXT);
CREATE TABLE IF NOT EXISTS sessoes (
  sessao TEXT PRIMARY KEY, projeto TEXT, inicio TEXT, fim TEXT, conta TEXT, organizacao TEXT,
  automatica INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS contas (
  conta TEXT PRIMARY KEY, organizacao TEXT, dominio TEXT, rotulo TEXT, manual INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_resp_ts ON respostas(ts);
CREATE INDEX IF NOT EXISTS ix_ferr_ts ON ferramentas(ts);
"""

MARCAS = ('"assistant"', '"tool_result"', '"session-owner"')  # filtro rapido antes do json.loads


def carregar_precos(caminho=os.path.join(comum.RAIZ_PLUGIN, "precos.json")):
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def preco_do_modelo(modelo, precos):
    """Casa pelo prefixo mais longo (aceita sufixo de data em modelos antigos)."""
    melhor = None
    for nome in precos["modelos"]:
        if modelo == nome or modelo.startswith(nome + "-"):
            if melhor is None or len(nome) > len(melhor):
                melhor = nome
    return precos["modelos"].get(melhor) if melhor else None


def tokens_cache_gravacao(usage):
    det = usage.get("cache_creation") or {}
    c5 = det.get("ephemeral_5m_input_tokens")
    c1 = det.get("ephemeral_1h_input_tokens")
    if c5 is None and c1 is None:  # formato antigo: sem detalhe, trata como 5m
        return usage.get("cache_creation_input_tokens", 0), 0
    return c5 or 0, c1 or 0


def custo(usage, modelo, velocidade, precos):
    """Retorna (custo_usd, sem_preco)."""
    p = preco_do_modelo(modelo or "", precos)
    if not p:
        return 0.0, 1
    base = p.get("fast") if velocidade == "fast" and p.get("fast") else p
    ent, sai = base["entrada"], base["saida"]
    leit = p.get("cache_leitura", p["entrada"] * precos["multiplicador_cache_leitura_padrao"])
    if base is not p:  # fast: leitura de cache acompanha o multiplicador
        leit = leit * (ent / p["entrada"])
    c5, c1 = tokens_cache_gravacao(usage)
    total = (usage.get("input_tokens", 0) * ent
             + c5 * ent * precos["multiplicador_cache_5m"]
             + c1 * ent * precos["multiplicador_cache_1h"]
             + usage.get("cache_read_input_tokens", 0) * leit
             + usage.get("output_tokens", 0) * sai)
    return total / 1_000_000, 0


def nome_projeto(pasta_projeto, cwd):
    if cwd:
        return os.path.basename(cwd.rstrip("\\/")) or cwd
    return os.path.basename(pasta_projeto)


def processar_arquivo(con, caminho, pasta_projeto, agente, precos):
    projeto = cwd = None
    sessao_arquivo = None
    conta = organizacao = None
    inicio = fim = None
    n = 0
    with open(caminho, encoding="utf-8", errors="replace") as f:
        for linha in f:
            if not any(m in linha for m in MARCAS) and projeto is not None:
                continue
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if projeto is None and d.get("cwd"):
                cwd = d["cwd"]
                projeto = nome_projeto(pasta_projeto, cwd)
            sessao = d.get("sessionId") or sessao_arquivo
            sessao_arquivo = sessao_arquivo or sessao
            tipo = d.get("type")
            ts = d.get("timestamp")
            if ts:
                inicio = min(inicio or ts, ts)
                fim = max(fim or ts, ts)
            if tipo == "session-owner":
                conta = d.get("accountUuid") or conta
                organizacao = d.get("organizationUuid") or organizacao
            elif tipo == "assistant":
                msg = d.get("message") or {}
                mid, usage = msg.get("id"), msg.get("usage")
                modelo = msg.get("model") or ""
                if not mid or not usage or modelo.startswith("<"):
                    continue
                ag = agente or ("subagente" if d.get("isSidechain") else "principal")
                valor, sem = custo(usage, modelo, usage.get("speed") or "standard", precos)
                c5, c1 = tokens_cache_gravacao(usage)
                con.execute(
                    "INSERT OR REPLACE INTO respostas VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (mid, projeto, sessao, ag, modelo, ts, usage.get("input_tokens", 0), c5, c1,
                     usage.get("cache_read_input_tokens", 0), usage.get("output_tokens", 0), valor, sem))
                n += 1
                for bloco in msg.get("content") or []:
                    if isinstance(bloco, dict) and bloco.get("type") == "tool_use" and bloco.get("id"):
                        con.execute(
                            "INSERT INTO ferramentas (id, projeto, sessao, agente, ferramenta, ts) "
                            "VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                            "ferramenta=excluded.ferramenta, agente=excluded.agente",
                            (bloco["id"], projeto, sessao, ag, bloco.get("name"), ts))
            elif tipo == "user":
                conteudo = (d.get("message") or {}).get("content")
                if isinstance(conteudo, list):
                    for bloco in conteudo:
                        if isinstance(bloco, dict) and bloco.get("type") == "tool_result" and bloco.get("is_error"):
                            con.execute("UPDATE ferramentas SET erro=1 WHERE id=?", (bloco.get("tool_use_id"),))
    if sessao_arquivo and agente is None:
        con.execute(
            "INSERT INTO sessoes VALUES (?,?,?,?,?,?,?) ON CONFLICT(sessao) DO UPDATE SET "
            "projeto=COALESCE(excluded.projeto, projeto), "
            "conta=COALESCE(excluded.conta, conta), organizacao=COALESCE(excluded.organizacao, organizacao), "
            "inicio=MIN(COALESCE(inicio, excluded.inicio), excluded.inicio), "
            "fim=MAX(COALESCE(fim, excluded.fim), excluded.fim), "
            "automatica=MAX(automatica, excluded.automatica)",
            (sessao_arquivo, projeto, inicio, fim, conta, organizacao, 1 if comum.pasta_temporaria(cwd) else 0))
    return n


def tipo_subagente(caminho_jsonl):
    meta = caminho_jsonl[:-len(".jsonl")] + ".meta.json"
    try:
        with open(meta, encoding="utf-8") as f:
            return json.load(f).get("agentType") or "subagente"
    except (OSError, ValueError):
        return "subagente"


def listar_arquivos(raiz):
    """(caminho, pasta_projeto, agente). Conversas principais antes dos subagentes."""
    principais, subs = [], []
    for pasta in sorted(glob.glob(os.path.join(raiz, "*"))):
        if not os.path.isdir(pasta):
            continue
        for arq in glob.glob(os.path.join(pasta, "*.jsonl")):
            principais.append((arq, pasta, None))
        for arq in glob.glob(os.path.join(pasta, "*", "subagents", "*.jsonl")):
            subs.append((arq, pasta, tipo_subagente(arq)))
    return principais + subs


def aprender_conta_atual(con, claude_json=os.path.join(comum.HOME, ".claude.json")):
    """Registra a conta logada agora, rotulada pelo dominio do e-mail. Nao sobrescreve rotulo manual."""
    try:
        with open(claude_json, encoding="utf-8") as f:
            a = json.load(f).get("oauthAccount") or {}
    except (OSError, ValueError):
        return
    if not a.get("accountUuid"):
        return
    dominio = (a.get("emailAddress") or "").split("@")[-1].lower()
    con.execute("INSERT INTO contas (conta, organizacao, dominio, rotulo) VALUES (?,?,?,?) "
                "ON CONFLICT(conta) DO UPDATE SET organizacao=excluded.organizacao, dominio=excluded.dominio, "
                "rotulo=CASE WHEN manual=1 THEN rotulo ELSE excluded.rotulo END",
                (a["accountUuid"], a.get("organizationUuid"), dominio, dominio or "nao identificada"))


def rotular(db, conta, rotulo):
    con = sqlite3.connect(db, timeout=30)
    con.executescript(ESQUEMA)
    achadas = [r[0] for r in con.execute("SELECT DISTINCT conta FROM sessoes WHERE conta LIKE ?", (conta + "%",))]
    if len(achadas) != 1:
        con.close()
        print(f"Prefixo '{conta}' casa com {len(achadas)} contas; use um prefixo unico.")
        return False
    con.execute("INSERT INTO contas (conta, rotulo, manual) VALUES (?,?,1) "
                "ON CONFLICT(conta) DO UPDATE SET rotulo=excluded.rotulo, manual=1", (achadas[0], rotulo))
    con.commit()
    con.close()
    print(f"Conta {achadas[0][:8]}... rotulada como '{rotulo}'.")
    return True


def coletar(raiz=None, db=None, quieto=False, claude_json=None):
    """Retorna (arquivos lidos, respostas processadas). Uma coleta por vez (arquivo de trava)."""
    raiz = raiz or comum.RAIZ_CONVERSAS
    db = db or comum.caminho_db()
    os.makedirs(os.path.dirname(db), exist_ok=True)
    trava = db + ".lock"
    try:
        if os.path.exists(trava) and time.time() - os.path.getmtime(trava) > 1800:
            os.remove(trava)  # trava velha (processo morto)
        fd = os.open(trava, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
    except FileExistsError:
        if not quieto:
            print("Outra coleta em andamento; saindo.")
        return 0, 0
    try:
        return _coletar(raiz, db, quieto, claude_json)
    finally:
        try:
            os.remove(trava)
        except OSError:
            pass


def _coletar(raiz, db, quieto, claude_json):
    precos = carregar_precos()
    con = sqlite3.connect(db, timeout=30)
    con.executescript(ESQUEMA)
    if claude_json:
        aprender_conta_atual(con, claude_json)
    else:
        aprender_conta_atual(con)
    vistos = {c: (t, m) for c, t, m in con.execute("SELECT caminho, tamanho, mtime FROM arquivos")}
    t0 = time.time()
    lidos = respostas = 0
    for caminho, pasta, agente in listar_arquivos(raiz):
        try:
            st = os.stat(caminho)
        except OSError:
            continue
        if vistos.get(caminho) == (st.st_size, st.st_mtime):
            continue
        respostas += processar_arquivo(con, caminho, pasta, agente, precos)
        con.execute("INSERT OR REPLACE INTO arquivos VALUES (?,?,?)", (caminho, st.st_size, st.st_mtime))
        lidos += 1
        if lidos % 50 == 0:
            con.commit()
    con.commit()
    con.close()
    if not quieto:
        print(f"Arquivos lidos: {lidos} | respostas processadas: {respostas} | {time.time() - t0:.1f}s")
    return lidos, respostas


def main():
    ap = argparse.ArgumentParser(description="Coleta local de uso do Claude Code (LLMhabits).")
    ap.add_argument("--raiz", default=None, help="pasta das conversas (padrao ~/.claude/projects)")
    ap.add_argument("--db", default=None, help="banco (padrao ~/.claude/llmhabits/llmhabits.db)")
    ap.add_argument("--quieto", action="store_true", help="sem saida e sem erro (uso no gancho)")
    ap.add_argument("--rotular", nargs=2, metavar=("PREFIXO_CONTA", "ROTULO"),
                    help="da um nome a uma conta, ex.: --rotular b0e9744f Trabalho")
    a = ap.parse_args()
    if a.rotular:
        rotular(a.db or comum.caminho_db(), *a.rotular)
        return
    try:
        coletar(a.raiz, a.db, quieto=a.quieto)
    except Exception as e:  # o gancho nunca atrapalha a conversa
        if not a.quieto:
            raise
        print(f"llmhabits: {e!r}", file=sys.stderr)


if __name__ == "__main__":
    main()
