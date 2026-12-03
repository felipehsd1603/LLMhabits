#!/usr/bin/env python3
"""
Nota de habitos de uso do Claude Code, a partir do banco local do LLMhabits.

Mede o periodo (padrao: ultimos 30 dias, todos os projetos), compara cada metrica com a
meta do metas.json, da nota de 0 a 100 por metrica e por dimensao e recomenda o que fazer
para o que esta no vermelho. Sessoes automaticas ficam fora (pasta temporaria, ignorar.txt).

  python -I scripts/habitos.py [--dias 30] [--projeto NOME] [--conta ROTULO] [--json] [--coletar]

Nao e avaliacao de desempenho: e um espelho para a propria pessoa.
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import comum  # noqa: E402
import coletar  # noqa: E402

LEITURA = ("Read", "Grep", "Glob")
EDICAO = ("Edit", "Write", "MultiEdit", "NotebookEdit")
SUBAGENTE = ("Agent", "Task")
SKILL = ("Skill",)
SEM_CONTA = "nao identificada"
ROTULO_FAIXA = {"verde": "no alvo", "amarelo": "atenção", "vermelho": "agir"}
CTX = "entrada + cache_5m + cache_1h + cache_leitura"


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _lim(d):
    return d.strftime("%Y-%m-%dT%H:%M:%S")


def _pico_simultaneo(intervalos):
    eventos = sorted([(i, 1) for i, _ in intervalos] + [(f, -1) for _, f in intervalos])
    atual = pico = 0
    for _, d in eventos:
        atual += d
        pico = max(pico, atual)
    return pico


def medir(con, dias=30, fim=None, projeto=None, conta=None, limite_contexto=300_000, ignoradas=None):
    """Valores brutos por id de metrica no periodo [fim - dias, fim]. None se nao houve sessao."""
    fim = fim or datetime.now(timezone.utc)
    desde = fim - timedelta(days=dias)
    if ignoradas is None:
        ignoradas = comum.ler_ignoradas()
    con.execute("CREATE TEMP TABLE IF NOT EXISTS _fora (sessao TEXT PRIMARY KEY)")
    con.execute("DELETE FROM _fora")
    con.execute("INSERT OR IGNORE INTO _fora SELECT sessao FROM sessoes WHERE automatica = 1")
    con.executemany("INSERT OR IGNORE INTO _fora VALUES (?)", [(s,) for s in ignoradas])

    def onde(t):
        sql = f" WHERE {t}.ts >= ? AND {t}.ts < ? AND {t}.sessao NOT IN (SELECT sessao FROM _fora)"
        args = [_lim(desde), _lim(fim + timedelta(seconds=1))]
        if projeto:
            sql += f" AND {t}.projeto = ?"
            args.append(projeto)
        if conta:
            sql += (f" AND {t}.sessao IN (SELECT s.sessao FROM sessoes s LEFT JOIN contas c ON c.conta = s.conta "
                    f"WHERE COALESCE(c.rotulo, ?) = ? OR s.conta LIKE ?)")
            args += [SEM_CONTA, conta, conta + "%"]
        return sql, args

    w, a = onde("r")
    ses = con.execute(f"SELECT r.sessao, MIN(r.ts), MAX(r.ts) FROM respostas r{w} GROUP BY 1", a).fetchall()
    if not ses:
        return None
    n_ses = len(ses)
    ent, leit, saida, custo = [x or 0 for x in con.execute(
        f"SELECT SUM({CTX}), SUM(cache_leitura), SUM(saida), SUM(custo_usd) FROM respostas r{w}", a).fetchone()]
    n_princ, longas = [x or 0 for x in con.execute(
        f"SELECT COUNT(*), SUM(CASE WHEN {CTX} > ? THEN 1 ELSE 0 END) FROM respostas r{w} AND r.agente = 'principal'",
        [limite_contexto] + a).fetchone()]
    wf, af = onde("f")
    ft = dict(con.execute(f"SELECT f.ferramenta, COUNT(*) FROM ferramentas f{wf} GROUP BY 1", af).fetchall())
    n_ft = sum(ft.values())
    n_leit = sum(ft.get(k, 0) for k in LEITURA)
    n_edit = sum(ft.get(k, 0) for k in EDICAO)
    erros = con.execute(f"SELECT SUM(f.erro) FROM ferramentas f{wf}", af).fetchone()[0] or 0

    def sessoes_com(tipos):
        return con.execute(f"SELECT COUNT(DISTINCT f.sessao) FROM ferramentas f{wf} "
                           f"AND f.ferramenta IN ({','.join('?' * len(tipos))})", af + list(tipos)).fetchone()[0] or 0

    intervalos = [(_dt(i), _dt(f)) for _, i, f in ses]
    horas = [(f - i).total_seconds() / 3600 for i, f in intervalos]
    dias_ativos = {i.date() for i, _ in intervalos}
    seq, d = 0, fim.date()
    if d not in dias_ativos:
        d -= timedelta(days=1)
    while d in dias_ativos:
        seq += 1
        d -= timedelta(days=1)
    por_dia = {}
    for i, f in intervalos:
        por_dia.setdefault(i.date(), []).append((i, f))
    pct = lambda parte, todo: 100.0 * parte / todo if todo else 0.0
    return {
        "_sessoes": n_ses,
        "_respostas": n_princ,
        "cache": pct(leit, ent),
        "contexto_longo": pct(longas, n_princ),
        "sessoes_curtas": pct(sum(h < 1 for h in horas), n_ses),
        "leitura_direcionada": pct(n_leit, n_ft),
        "saida_entrada": pct(saida, ent),
        "ferramentas_distintas": float(len(ft)),
        "sessoes_subagente": pct(sessoes_com(SUBAGENTE), n_ses),
        "sessoes_skill": pct(sessoes_com(SKILL), n_ses),
        "leitura_por_edicao": n_leit / n_edit if n_edit else float(n_leit),
        "dias_ativos": pct(len(dias_ativos), dias),
        "sequencia_dias": float(seq),
        "custo_sessao": custo / n_ses,
        "erro_ferramenta": pct(erros, n_ft),
        "sessoes_simultaneas": sum(_pico_simultaneo(v) for v in por_dia.values()) / len(por_dia),
    }


def faixa(nota, cfg):
    f = cfg["faixas"]
    return "verde" if nota >= f["verde"] else ("amarelo" if nota >= f["amarelo"] else "vermelho")


def avaliar(valores, cfg):
    """Junta valor medido e meta: lista de metricas com nota (0 a 100) e faixa."""
    saida = []
    for m in cfg["metricas"]:
        if m["id"] not in valores:
            continue
        v, meta = valores[m["id"]], m["meta"]
        if m["sentido"] == "maior":
            nota = min(100.0, 100.0 * v / meta) if meta else 0.0
        else:
            nota = 100.0 if v <= meta else max(0.0, 100.0 * meta / v)
        nota = round(nota)
        saida.append(dict(m, valor=v, nota=nota, faixa=faixa(nota, cfg)))
    return saida


def notas(metricas, cfg):
    """({dimensao: nota}, nota geral ponderada pelos pesos)."""
    por_dim = {}
    for d in cfg["dimensoes"]:
        ns = [m["nota"] for m in metricas if m["dimensao"] == d]
        if ns:
            por_dim[d] = round(sum(ns) / len(ns))
    peso = sum(cfg["pesos"][d] for d in por_dim)
    total = round(sum(cfg["pesos"][d] * n for d, n in por_dim.items()) / peso) if peso else 0
    return por_dim, total


def _num(v, casas):
    return f"{v:,.{casas}f}".replace(",", "#").replace(".", ",").replace("#", ".")


def fmt_valor(m):
    v, u = m["valor"], m["unidade"]
    if u == "US$":
        return "US$ " + _num(v, 2)
    if float(v).is_integer() or abs(v) >= 10:
        return _num(v, 0) + u
    return _num(v, 2) + u


def fmt_meta(m):
    sinal = "≥ " if m["sentido"] == "maior" else "≤ "
    valor = f"{m['meta']:g}".replace(".", ",")
    return sinal + ("US$ " + valor if m["unidade"] == "US$" else valor + m["unidade"])


def resumo(con, dias=30, projeto=None, conta=None, fim=None, cfg=None, ignoradas=None):
    """Tudo que o comando e o painel mostram. None se nao houve uso no periodo."""
    cfg = cfg or comum.carregar_metas()
    fim = fim or datetime.now(timezone.utc)
    lim = cfg["aviso_contexto"]["limiar"]
    valores = medir(con, dias, fim, projeto, conta, lim, ignoradas)
    if valores is None:
        return None
    metricas = avaliar(valores, cfg)
    por_dim, total = notas(metricas, cfg)
    # so compara com o periodo anterior quando o banco cobre ele inteiro: o Claude Code apaga
    # conversas antigas, entao antes disso o periodo anterior estaria incompleto e a diferenca, errada
    primeiro = con.execute("SELECT MIN(ts) FROM respostas").fetchone()[0]
    compara_em = (_dt(primeiro) + timedelta(days=2 * dias)) if primeiro else None
    antes = None
    if compara_em and compara_em <= fim:
        antes = medir(con, dias, fim - timedelta(days=dias), projeto, conta, lim, ignoradas)
    dim_antes, total_antes = notas(avaliar(antes, cfg), cfg) if antes else ({}, None)
    for m in metricas:
        m["valor_fmt"], m["meta_fmt"] = fmt_valor(m), fmt_meta(m)
    return {
        "dias": dias, "projeto": projeto, "conta": conta, "sessoes": valores["_sessoes"],
        "limite_contexto": lim,
        "total": total, "faixa": faixa(total, cfg), "total_antes": total_antes,
        "compara_em": compara_em.strftime("%d/%m/%Y") if compara_em and compara_em > fim else None,
        "dimensoes": [{"id": d, "nome": cfg["dimensoes"][d], "nota": n, "faixa": faixa(n, cfg),
                       "antes": dim_antes.get(d)} for d, n in por_dim.items()],
        "metricas": metricas,
        "fazer": sorted((m for m in metricas if m["faixa"] == "vermelho" and m["dica"]), key=lambda m: m["nota"]),
        "nao_medidos": cfg.get("nao_medidos", ""),
    }


def _delta(r):
    """Frase de comparacao com o periodo anterior, ou quando ela passa a existir."""
    if r["total_antes"] is None:
        return (f" Comparação com os {r['dias']} dias anteriores a partir de {r['compara_em']} "
                "(ainda falta histórico).") if r["compara_em"] else ""
    d = r["total"] - r["total_antes"]
    return f" Nos {r['dias']} dias anteriores: {r['total_antes']} ({'+' if d > 0 else ''}{d})."


def texto(r):
    escopo = (f"projeto {r['projeto']}" if r["projeto"] else "todos os projetos") + (f", conta {r['conta']}" if r["conta"] else "")
    linhas = [
        f"LLMhabits: hábitos de uso do Claude Code (últimos {r['dias']} dias, {escopo}, {r['sessoes']} sessões)",
        f"Nota geral: {r['total']} ({ROTULO_FAIXA[r['faixa']]})." + _delta(r),
        " | ".join(f"{d['nome']} {d['nota']}" + (f" (antes {d['antes']})" if d["antes"] is not None and d["antes"] != d["nota"] else "")
                   for d in r["dimensoes"]),
        "",
        "O que fazer agora",
    ]
    if r["fazer"]:
        linhas += [f"- {m['nome']}: {m['valor_fmt']} (meta {m['meta_fmt']}). {m['dica']}" for m in r["fazer"]]
    else:
        linhas.append("- Nada no vermelho.")
    nomes = {d["id"]: d["nome"] for d in r["dimensoes"]}
    cab = ["dimensão", "métrica", "valor", "meta", "nota", "situação", "fonte da meta"]
    tab = [[nomes.get(m["dimensao"], m["dimensao"]), m["nome"].replace("acima do limite", f"acima de {r['limite_contexto'] // 1000} mil"),
            m["valor_fmt"], m["meta_fmt"], str(m["nota"]), ROTULO_FAIXA[m["faixa"]], m["fonte"]] for m in r["metricas"]]
    larg = [max(len(c), *(len(l[i]) for l in tab)) for i, c in enumerate(cab)]
    linhas += ["", "Métricas", "  ".join(c.ljust(larg[i]) for i, c in enumerate(cab))]
    linhas += ["  ".join(v.ljust(larg[i]) for i, v in enumerate(l)) for l in tab]
    linhas += ["", f"Não medidos: {r['nao_medidos']}.",
               "Tudo fica nesta máquina. Não é avaliação de desempenho."]
    return "\n".join(linhas)


def abrir_banco(db=None, forcar_coleta=False):
    """Conecta no banco; faz a primeira coleta se ele ainda nao existe."""
    db = db or comum.caminho_db()
    if forcar_coleta or not os.path.exists(db):
        if not os.path.exists(db):
            print("Primeira coleta: lendo as conversas de todos os projetos (pode levar um minuto)...", file=sys.stderr)
        coletar.coletar(db=db, quieto=True)
    return sqlite3.connect(db, timeout=30)


def main():
    ap = argparse.ArgumentParser(description="Nota de hábitos de uso do Claude Code (LLMhabits).")
    ap.add_argument("--dias", type=int, default=30)
    ap.add_argument("--projeto", help="nome da pasta do projeto; padrão: todos")
    ap.add_argument("--conta", help="rótulo da conta (domínio do e-mail ou nome dado com coletar.py --rotular)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--coletar", action="store_true", help="atualiza o banco antes de calcular")
    ap.add_argument("--db", default=None)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    con = abrir_banco(a.db, a.coletar)
    try:
        r = resumo(con, a.dias, a.projeto, a.conta)
    finally:
        con.close()
    if r is None:
        print(json.dumps(None) if a.json else f"Sem uso registrado nos últimos {a.dias} dias para esse filtro.")
        return
    print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else texto(r))


if __name__ == "__main__":
    main()
