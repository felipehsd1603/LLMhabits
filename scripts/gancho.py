#!/usr/bin/env python3
"""
Gancho rapido do LLMhabits, na abertura da sessao (inicio) e ao fim de cada resposta (fim).
Recebe do Claude Code, pela entrada padrao, o JSON com session_id e transcript_path.
Nunca atrapalha a conversa.

  python -I scripts/gancho.py inicio|fim

1. Execucao automatica (variavel LLMHABITS_IGNORAR definida): marca a sessao em ignorar.txt,
   para ela nao entrar na nota de habitos, e sai sem avisar nada. Vale nos dois momentos: a
   marca na abertura cobre a sessao que termina sem disparar o gancho de fim.
2. Conversa longa (so no fim): avisa na tela quando o contexto relido a cada resposta passa do
   limiar (metas.json, aviso_contexto) e de novo a cada passo a mais. O aviso nao entra no
   contexto do modelo.
"""
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import comum  # noqa: E402

CAUDA = 400_000  # bytes lidos do fim da conversa


def contexto_atual(transcript):
    """Tokens de contexto da ultima resposta da conversa principal."""
    with open(transcript, "rb") as f:
        f.seek(0, 2)
        tam = f.tell()
        f.seek(max(0, tam - CAUDA))
        linhas = f.read().decode("utf-8", errors="replace").splitlines()
    for linha in reversed(linhas):
        if '"assistant"' not in linha or '"usage"' not in linha:
            continue
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("type") != "assistant" or d.get("isSidechain"):
            continue
        u = (d.get("message") or {}).get("usage") or {}
        return (u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                + u.get("cache_read_input_tokens", 0))
    return 0


def aviso(sessao, transcript, cfg):
    """Texto do aviso, ou None se nao e hora de avisar. Guarda o ultimo nivel avisado por sessao."""
    limiar, passo = cfg["aviso_contexto"]["limiar"], cfg["aviso_contexto"]["passo"]
    ctx = contexto_atual(transcript)
    if ctx < limiar:
        return None
    nivel = limiar + ((ctx - limiar) // passo) * passo
    arq = os.path.join(comum.pasta_dados(), "aviso_contexto.json")
    estado = {}
    if os.path.exists(arq):
        try:
            with open(arq, encoding="utf-8") as f:
                estado = json.load(f)
        except (OSError, ValueError):
            estado = {}
    if estado.get(sessao, 0) >= nivel:
        return None
    estado[sessao] = nivel
    if len(estado) > 300:  # mantem o arquivo pequeno
        estado = dict(list(estado.items())[-200:])
    os.makedirs(comum.pasta_dados(), exist_ok=True)
    with open(arq, "w", encoding="utf-8") as f:
        json.dump(estado, f)
    return (f"LLMhabits: conversa longa, cerca de {ctx // 1000} mil tokens relidos a cada resposta. "
            "Se o assunto mudou, abra uma conversa nova ou use /compact.")


def main(modo=None):
    try:
        modo = modo or (sys.argv[1] if len(sys.argv) > 1 else "fim")
        dados = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
        sessao, transcript = dados.get("session_id"), dados.get("transcript_path")
        if os.environ.get("LLMHABITS_IGNORAR"):
            comum.marcar_ignorada(sessao)
            return
        if modo != "fim" or not sessao or not transcript or not os.path.exists(transcript):
            return
        msg = aviso(sessao, transcript, comum.carregar_metas())
        if msg:
            sys.stdout.reconfigure(encoding="utf-8")
            print(json.dumps({"systemMessage": msg}, ensure_ascii=False))
    except Exception:
        pass


if __name__ == "__main__":
    main()
