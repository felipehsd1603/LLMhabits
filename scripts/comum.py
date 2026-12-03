#!/usr/bin/env python3
"""Caminhos e configuracao comuns do LLMhabits. So biblioteca padrao."""
import json
import os
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ_PLUGIN = os.path.dirname(AQUI)
HOME = os.path.expanduser("~")
RAIZ_CONVERSAS = os.path.join(HOME, ".claude", "projects")


def pasta_dados():
    """Tudo que o LLMhabits grava fica aqui (LLMHABITS_HOME troca a pasta, usado nos testes)."""
    return os.environ.get("LLMHABITS_HOME") or os.path.join(HOME, ".claude", "llmhabits")


def caminho_db():
    return os.path.join(pasta_dados(), "llmhabits.db")


def caminho_ignorar():
    return os.path.join(pasta_dados(), "ignorar.txt")


def carregar_metas():
    """metas.json do plugin, com ajustes opcionais de ~/.claude/llmhabits/metas.json."""
    with open(os.path.join(RAIZ_PLUGIN, "metas.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    local = os.path.join(pasta_dados(), "metas.json")
    if os.path.exists(local):
        try:
            with open(local, encoding="utf-8") as f:
                ajuste = json.load(f)
        except (OSError, ValueError):
            ajuste = {}
        for m in cfg["metricas"]:
            if m["id"] in (ajuste.get("metas") or {}):
                m["meta"] = ajuste["metas"][m["id"]]
                m["fonte"] = "local"
        for chave in ("pesos", "faixas", "aviso_contexto"):
            if isinstance(ajuste.get(chave), dict):
                cfg[chave].update(ajuste[chave])
    return cfg


def pasta_temporaria(cwd):
    """True se a conversa rodou numa pasta temporaria do sistema (execucao automatica, nao projeto)."""
    c = (cwd or "").replace("\\", "/").lower().rstrip("/") + "/"
    if c == "/":
        return False
    if c.startswith("/tmp/") or any(m in c for m in ("/appdata/local/temp/", "/var/folders/", "/private/tmp/")):
        return True
    t = tempfile.gettempdir().replace("\\", "/").lower().rstrip("/") + "/"
    return c.startswith(t)


def ler_ignoradas():
    """Sessoes marcadas para ficar fora da nota: uma por linha; '#' comenta."""
    try:
        with open(caminho_ignorar(), encoding="utf-8") as f:
            return {l.split("#")[0].strip() for l in f if l.split("#")[0].strip()}
    except OSError:
        return set()


def marcar_ignorada(sessao):
    if not sessao or sessao in ler_ignoradas():
        return
    os.makedirs(pasta_dados(), exist_ok=True)
    with open(caminho_ignorar(), "a", encoding="utf-8") as f:
        f.write(sessao + "\n")
