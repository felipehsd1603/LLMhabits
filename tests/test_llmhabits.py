#!/usr/bin/env python3
"""Testes do LLMhabits. Nao chamam o Claude nem leem as conversas reais: python -I tests/test_llmhabits.py"""
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
import comum  # noqa: E402
import coletar as c  # noqa: E402
import gancho as g  # noqa: E402
import habitos as h  # noqa: E402
import painel as p  # noqa: E402

FIM = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)  # "agora" fixo dos testes
CWD = "c:\\x\\Projeto Teste"


def ts(dias_atras=0, hora=10, minuto=0):
    return (FIM - timedelta(days=dias_atras)).replace(hour=hora, minute=minuto).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def resposta(mid, sessao="S1", quando=None, modelo="claude-opus-5-5", entrada=10, c5=0, c1=1000, leit=2000, saida=100,
             conteudo=None, cwd=CWD, sidechain=False):
    return {"type": "assistant", "sessionId": sessao, "timestamp": quando or ts(), "cwd": cwd, "isSidechain": sidechain,
            "message": {"id": mid, "model": modelo, "content": conteudo or [],
                        "usage": {"input_tokens": entrada, "cache_creation_input_tokens": c5 + c1,
                                  "cache_read_input_tokens": leit, "output_tokens": saida,
                                  "cache_creation": {"ephemeral_5m_input_tokens": c5, "ephemeral_1h_input_tokens": c1},
                                  "speed": "standard"}}}


def uso(tid, nome):
    return {"type": "tool_use", "id": tid, "name": nome, "input": {}}


def falha(tid, sessao="S1"):
    return {"type": "user", "sessionId": sessao, "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid, "is_error": True, "content": "falhou"}]}}


def gravar(caminho, registros, modo="w"):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, modo, encoding="utf-8") as f:
        for r in registros:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["LLMHABITS_HOME"] = os.path.join(self.tmp, "dados")
        os.environ.pop("LLMHABITS_IGNORAR", None)
        self.raiz = os.path.join(self.tmp, "projects")
        self.proj = os.path.join(self.raiz, "c--x-Projeto-Teste")
        self.db = comum.caminho_db()
        self.conta_json = os.path.join(self.tmp, "claude.json")
        with open(self.conta_json, "w", encoding="utf-8") as f:
            json.dump({"oauthAccount": {"accountUuid": "conta-1", "organizationUuid": "org-1",
                                        "emailAddress": "pessoa@exemplo.com.br"}}, f)

    def tearDown(self):
        os.environ.pop("LLMHABITS_HOME", None)
        os.environ.pop("LLMHABITS_IGNORAR", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def coletar(self):
        return c.coletar(self.raiz, self.db, quieto=True, claude_json=self.conta_json)

    def sessao_padrao(self):
        """S1: 2 respostas (a segunda com contexto longo), 6 ferramentas (1 com erro), dono da sessao."""
        gravar(os.path.join(self.proj, "S1.jsonl"), [
            {"type": "user", "sessionId": "S1", "timestamp": ts(minuto=0), "cwd": CWD, "message": {"role": "user", "content": "oi"}},
            resposta("m1", conteudo=[uso("t1", "Read"), uso("t2", "Read"), uso("t3", "Edit")]),
            resposta("m1", conteudo=[uso("t1", "Read"), uso("t2", "Read"), uso("t3", "Edit")]),  # mesma resposta repetida
            resposta("m2", quando=ts(minuto=20), leit=400_000, conteudo=[uso("t4", "Skill"), uso("t5", "Agent"), uso("t6", "Bash")]),
            falha("t6"),
            {"type": "session-owner", "accountUuid": "conta-1", "organizationUuid": "org-1", "sessionId": "S1"},
        ])

    def con(self):
        return sqlite3.connect(self.db)


class TestColeta(Base):
    def test_sem_duplicar_custo_erro_e_subagente(self):
        self.sessao_padrao()
        sub = os.path.join(self.proj, "S1", "subagents", "agent-abc.jsonl")
        gravar(sub, [resposta("m3", modelo="claude-sonnet-5-5", c1=0, leit=0, entrada=1000, saida=1000),
                     resposta("m4", modelo="claude-modelo-inexistente-9")])
        with open(sub[:-6] + ".meta.json", "w", encoding="utf-8") as f:
            json.dump({"agentType": "revisor"}, f)
        self.coletar()
        con = self.con()
        linhas = con.execute("SELECT id, agente, projeto, custo_usd, sem_preco FROM respostas ORDER BY id").fetchall()
        self.assertEqual([l[0] for l in linhas], ["m1", "m2", "m3", "m4"])
        self.assertEqual(linhas[0][1:3], ("principal", "Projeto Teste"))
        # opus-5-5: 10*4 + 1000*4*2 + 2000*0.20 + 100*20 = 10440 / 1e6
        self.assertAlmostEqual(linhas[0][3], 10440 / 1e6, places=9)
        self.assertEqual(linhas[2][1], "revisor")
        # sonnet-5-5: 1000*2 + 1000*10 = 12000 / 1e6
        self.assertAlmostEqual(linhas[2][3], 12000 / 1e6, places=9)
        self.assertEqual(linhas[3][4], 1)
        ferr = {r[0]: r[1:] for r in con.execute("SELECT id, ferramenta, erro FROM ferramentas")}
        self.assertEqual(len(ferr), 6)
        self.assertEqual((ferr["t1"], ferr["t6"]), (("Read", 0), ("Bash", 1)))
        self.assertEqual(con.execute("SELECT conta, organizacao, automatica FROM sessoes WHERE sessao='S1'").fetchone(),
                         ("conta-1", "org-1", 0))
        colunas = {r[1] for r in con.execute("PRAGMA table_info(sessoes)")}
        self.assertNotIn("titulo", colunas)  # nao guarda titulo nem conteudo de conversa
        con.close()

    def test_incremental(self):
        self.sessao_padrao()
        self.coletar()
        self.assertEqual(self.coletar()[0], 0)
        time.sleep(0.05)
        gravar(os.path.join(self.proj, "S1.jsonl"), [resposta("m9", quando=ts(minuto=40))], modo="a")
        self.assertEqual(self.coletar()[0], 1)
        con = self.con()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM respostas").fetchone()[0], 3)
        con.close()

    def test_preco_prefixo_e_fast(self):
        precos = c.carregar_precos()
        self.assertIsNotNone(c.preco_do_modelo("claude-opus-4-6-20260101", precos))
        self.assertIsNone(c.preco_do_modelo("claude-opus-4", precos))
        u = {"input_tokens": 1_000_000, "output_tokens": 0}
        self.assertAlmostEqual(c.custo(u, "claude-opus-5-5", "fast", precos)[0], 8.0)
        self.assertAlmostEqual(c.custo(u, "claude-opus-5-5", "standard", precos)[0], 4.0)

    def test_conta_rotulada_pelo_dominio_e_renomeada(self):
        self.sessao_padrao()
        self.coletar()
        con = self.con()
        self.assertEqual(con.execute("SELECT rotulo, manual FROM contas WHERE conta='conta-1'").fetchone(), ("exemplo.com.br", 0))
        con.close()
        self.assertTrue(c.rotular(self.db, "conta", "Trabalho"))
        self.coletar()  # a coleta seguinte nao desfaz o nome dado a mao
        con = self.con()
        self.assertEqual(con.execute("SELECT rotulo, manual FROM contas WHERE conta='conta-1'").fetchone(), ("Trabalho", 1))
        self.assertIsNotNone(h.medir(con, 30, FIM, conta="Trabalho", ignoradas=set()))
        self.assertIsNone(h.medir(con, 30, FIM, conta="Outra", ignoradas=set()))
        con.close()


class TestExclusoes(Base):
    def test_regra_da_pasta_temporaria(self):
        sim = ["C:\\Users\\FULANO~1\\AppData\\Local\\Temp\\tmpabc12", "/tmp/x", "/private/tmp/y",
               "/var/folders/ab/cd/T/tmp123", os.path.join(tempfile.gettempdir(), "qualquer")]
        nao = [CWD, "/home/pessoa/tmpdir", "/Users/pessoa/projetos/temp", None, ""]
        self.assertTrue(all(comum.pasta_temporaria(x) for x in sim))
        self.assertFalse(any(comum.pasta_temporaria(x) for x in nao))

    def test_sessao_em_pasta_temporaria_fica_fora(self):
        self.sessao_padrao()
        temp = "C:\\Users\\FULANO~1\\AppData\\Local\\Temp\\tmpabc12"
        gravar(os.path.join(self.raiz, "C--Users-FULANO-1-AppData-Local-Temp-tmpabc12", "T1.jsonl"),
               [resposta("x1", sessao="T1", cwd=temp), resposta("x2", sessao="T1", cwd=temp, quando=ts(minuto=5))])
        self.coletar()
        con = self.con()
        self.assertEqual(con.execute("SELECT automatica FROM sessoes WHERE sessao='T1'").fetchone()[0], 1)
        self.assertEqual(h.medir(con, 30, FIM, ignoradas=set())["_sessoes"], 1)
        con.close()

    def test_gancho_marca_execucao_automatica(self):
        self.sessao_padrao()
        self.coletar()
        os.environ["LLMHABITS_IGNORAR"] = "1"
        entrada = json.dumps({"session_id": "S1", "transcript_path": os.path.join(self.proj, "S1.jsonl")}).encode()
        original = sys.stdin
        try:
            for modo in ("inicio", "fim"):  # marca na abertura e no fim, sem duplicar a linha
                sys.stdin = io.TextIOWrapper(io.BytesIO(entrada))
                g.main(modo)
        finally:
            sys.stdin = original
        with open(comum.caminho_ignorar(), encoding="utf-8") as f:
            self.assertEqual(f.read().split(), ["S1"])
        con = self.con()
        self.assertIsNone(h.medir(con, 30, FIM))  # a unica sessao foi ignorada
        con.close()

    def test_lista_manual_aceita_comentario(self):
        os.makedirs(comum.pasta_dados(), exist_ok=True)
        with open(comum.caminho_ignorar(), "w", encoding="utf-8") as f:
            f.write("# rodadas de teste\nS1\n\nS2  # outra\n")
        self.assertEqual(comum.ler_ignoradas(), {"S1", "S2"})


class TestAviso(Base):
    def test_avisa_uma_vez_por_nivel(self):
        cfg = comum.carregar_metas()
        arq = os.path.join(self.proj, "S1.jsonl")
        gravar(arq, [resposta("m1", leit=100_000)])
        self.assertIsNone(g.aviso("S1", arq, cfg))  # abaixo do limiar
        gravar(arq, [resposta("m2", entrada=1000, c1=0, leit=349_000)], modo="a")
        self.assertIn("350 mil", g.aviso("S1", arq, cfg))
        self.assertIsNone(g.aviso("S1", arq, cfg))  # mesmo nivel: nao repete
        gravar(arq, [resposta("m3", entrada=1000, c1=0, leit=409_000)], modo="a")
        self.assertIn("410 mil", g.aviso("S1", arq, cfg))  # passou um passo: avisa de novo


class TestNotas(Base):
    def test_medidas_do_periodo(self):
        self.sessao_padrao()
        self.coletar()
        con = self.con()
        v = h.medir(con, 30, FIM, ignoradas=set())
        con.close()
        self.assertEqual((v["_sessoes"], v["_respostas"]), (1, 2))
        self.assertAlmostEqual(v["contexto_longo"], 50.0)           # 1 de 2 respostas acima de 300 mil
        self.assertAlmostEqual(v["leitura_direcionada"], 100 * 2 / 6)
        self.assertAlmostEqual(v["leitura_por_edicao"], 2.0)
        self.assertAlmostEqual(v["erro_ferramenta"], 100 * 1 / 6)
        self.assertEqual((v["ferramentas_distintas"], v["sessoes_skill"], v["sessoes_subagente"]), (5.0, 100.0, 100.0))
        self.assertAlmostEqual(v["cache"], 100 * 402_000 / (3010 + 401_010))
        self.assertEqual((v["sessoes_curtas"], v["sequencia_dias"]), (100.0, 1.0))

    def test_nota_faixa_e_peso(self):
        cfg = comum.carregar_metas()
        met = {m["id"]: m for m in h.avaliar({"cache": 25.0, "custo_sessao": 10.0, "leitura_por_edicao": 2.9}, cfg)}
        self.assertEqual((met["cache"]["nota"], met["cache"]["faixa"]), (50, "vermelho"))       # metade da meta
        self.assertEqual(met["custo_sessao"]["nota"], 50)                                       # dobro do teto
        self.assertEqual((met["leitura_por_edicao"]["nota"], met["leitura_por_edicao"]["faixa"]), (100, "verde"))
        por_dim, total = h.notas(list(met.values()), cfg)
        self.assertEqual(por_dim, {"contexto": 50, "autonomia": 100, "entrega": 50})
        self.assertEqual(total, round((20 * 50 + 25 * 100 + 20 * 50) / 65))
        self.assertEqual([h.faixa(n, cfg) for n in (80, 79, 60, 59)], ["verde", "amarelo", "amarelo", "vermelho"])

    def test_metas_ajustadas_na_maquina(self):
        os.makedirs(comum.pasta_dados(), exist_ok=True)
        with open(os.path.join(comum.pasta_dados(), "metas.json"), "w", encoding="utf-8") as f:
            json.dump({"metas": {"cache": 25}, "pesos": {"autonomia": 0}}, f)
        cfg = comum.carregar_metas()
        met = h.avaliar({"cache": 25.0, "custo_sessao": 10.0, "leitura_por_edicao": 2.9}, cfg)
        cache = next(m for m in met if m["id"] == "cache")
        self.assertEqual((cache["nota"], cache["fonte"]), (100, "local"))
        self.assertEqual(h.notas(met, cfg)[1], 75)  # (20*100 + 0*100 + 20*50) / 40

    def test_formato_dos_numeros(self):
        f = lambda v, u: h.fmt_valor({"valor": v, "unidade": u})
        self.assertEqual([f(10.414, "US$"), f(0.38, "%"), f(5.0, " dias"), f(97.8, "%"), f(1.48, "x")],
                         ["US$ 10,41", "0,38%", "5 dias", "98%", "1,48x"])
        self.assertEqual(h.fmt_meta({"meta": 1.8, "sentido": "maior", "unidade": "%"}), "≥ 1,8%")
        self.assertEqual(h.fmt_meta({"meta": 5, "sentido": "menor", "unidade": "US$"}), "≤ US$ 5")


class TestResumoEPagina(Base):
    def sessoes_em(self, *dias_atras):
        for n, d in enumerate(dias_atras):
            sid = f"H{n}"
            gravar(os.path.join(self.proj, sid + ".jsonl"),
                   [resposta(f"{sid}a", sessao=sid, quando=ts(d), conteudo=[uso(f"{sid}t", "Read")])])

    def test_compara_so_quando_o_historico_cobre_o_periodo_anterior(self):
        self.sessoes_em(1, 40)
        self.coletar()
        con = self.con()
        r = h.resumo(con, 30, fim=FIM, ignoradas=set())
        con.close()
        self.assertIsNone(r["total_antes"])
        self.assertEqual(r["compara_em"], (FIM - timedelta(days=40)).replace(hour=10, minute=0).__add__(timedelta(days=60)).strftime("%d/%m/%Y"))
        self.assertIn("ainda falta histórico", h.texto(r))
        self.sessoes_em(1, 40, 70)  # agora ha dado com mais de 60 dias
        self.coletar()
        con = self.con()
        r = h.resumo(con, 30, fim=FIM, ignoradas=set())
        con.close()
        self.assertIsNotNone(r["total_antes"])
        self.assertIsNone(r["compara_em"])
        self.assertIn("dias anteriores:", h.texto(r))

    def test_sem_uso_no_periodo(self):
        self.sessoes_em(45)
        self.coletar()
        con = self.con()
        self.assertIsNone(h.resumo(con, 30, fim=FIM, ignoradas=set()))
        con.close()

    def test_pagina(self):
        self.sessao_padrao()
        self.coletar()
        con = self.con()
        r = h.resumo(con, 30, fim=FIM, ignoradas=set())
        con.close()
        pagina = p.montar(r, "0.1.0")
        for trecho in ("LLMhabits", "Por dimensão", "O que fazer agora", "Ver como tabela", "Não é avaliação de desempenho",
                       "acima de 300 mil"):
            self.assertIn(trecho, pagina)
        self.assertNotIn("None", pagina)
        self.assertEqual(pagina.count('class="lin '), len(r["metricas"]))
        # toda situacao vem com icone e rotulo, nunca so cor
        self.assertEqual(pagina.count('class="selo '), 1 + len(r["dimensoes"]) + len(r["metricas"]))


if __name__ == "__main__":
    unittest.main(verbosity=1)
