#!/usr/bin/env python3
"""
Gera a pagina local do LLMhabits (~/.claude/llmhabits/painel.html): nota geral, nota por
dimensao, o que fazer agora e a lista de metricas. Pagina unica, sem servidor e sem rede.

  python -I scripts/painel.py [--dias 30] [--projeto NOME] [--conta ROTULO] [--saida ARQ] [--abrir]
"""
import argparse
import html
import json
import os
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import comum  # noqa: E402
import habitos  # noqa: E402

# situacao sempre com icone e rotulo, nunca so cor
ICONE = {"verde": "✓", "amarelo": "!", "vermelho": "✕"}

CSS = """
:root { --plano:#15171c; --sup:#1e2128; --linha:#2e323c; --tinta:#f2f4f7; --tinta2:#9aa1ad;
  --acento:#38bdf8; --verde:#16a34a; --amarelo:#f59e0b; --vermelho:#dc2626; }
* { box-sizing: border-box; }
body { margin:0; background:var(--plano); color:var(--tinta); font:14px/1.5 "Segoe UI", Inter, system-ui, -apple-system, Arial, sans-serif; }
main { max-width:1080px; margin:0 auto; padding:32px 24px 48px; }
h1 { font-size:20px; margin:0; font-weight:600; } h1 b { color:var(--acento); font-weight:700; }
h2 { font-size:12px; letter-spacing:1.4px; text-transform:uppercase; color:var(--tinta2); font-weight:600; margin:36px 0 12px; }
h3 { font-size:13px; color:var(--tinta2); font-weight:600; margin:20px 0 4px; }
.sub { color:var(--tinta2); font-size:13px; margin:4px 0 0; }
.heroi { display:flex; align-items:center; gap:20px; margin-top:28px; flex-wrap:wrap; }
.heroi .num { font-size:64px; font-weight:600; line-height:1; }
.heroi .rot { color:var(--tinta2); font-size:13px; }
.selo { display:inline-flex; align-items:center; gap:6px; font-size:12px; color:var(--tinta); white-space:nowrap; }
.selo i { width:16px; height:16px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center;
  font-style:normal; font-size:10px; font-weight:700; color:#0b0b0b; }
.verde i, .verde .cheio { background:var(--verde); } .amarelo i, .amarelo .cheio { background:var(--amarelo); }
.vermelho i, .vermelho .cheio { background:var(--vermelho); } .verde i, .vermelho i { color:#fff; }
.cartoes { display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:12px; }
.cartao { background:var(--sup); border:1px solid var(--linha); border-radius:6px; padding:14px 16px; }
.cartao .nome { color:var(--tinta2); font-size:12px; } .cartao .num { font-size:30px; font-weight:600; line-height:1.2; }
.cartao .mini { color:var(--tinta2); font-size:11px; margin-top:6px; }
.fazer { background:var(--sup); border:1px solid var(--linha); border-left:3px solid var(--acento); border-radius:4px; padding:12px 16px; margin-bottom:8px; }
.fazer b { font-weight:600; } .fazer .fig { color:var(--tinta2); font-size:12px; margin-left:8px; }
.fazer p { margin:4px 0 0; color:#d5dae2; font-size:13px; }
.lin { position:relative; display:grid; grid-template-columns:minmax(200px, 1.4fr) minmax(140px, 1fr) 84px 92px 96px; gap:14px;
  align-items:center; padding:9px 8px; border-bottom:1px solid var(--linha); border-radius:4px; outline:0; }
.lin:hover, .lin:focus { background:rgba(255,255,255,.05); }
.lin .v { text-align:right; font-variant-numeric:tabular-nums; } .lin .m { color:var(--tinta2); font-size:12px; font-variant-numeric:tabular-nums; }
.trilho { position:relative; height:8px; border-radius:4px; overflow:hidden; }
.trilho .fundo { position:absolute; inset:0; opacity:.24; } .trilho .cheio { position:absolute; left:0; top:0; bottom:0; border-radius:0 4px 4px 0; }
.verde .fundo { background:var(--verde); } .amarelo .fundo { background:var(--amarelo); } .vermelho .fundo { background:var(--vermelho); }
.dica { display:none; position:absolute; left:8px; top:100%; z-index:2; background:#262a33; border:1px solid var(--linha); border-radius:4px;
  padding:6px 10px; font-size:12px; color:var(--tinta); box-shadow:0 6px 18px rgba(0,0,0,.4); max-width:560px; }
.lin:hover .dica, .lin:focus .dica { display:block; }
details { margin-top:18px; } summary { cursor:pointer; color:var(--tinta2); font-size:13px; }
table { width:100%; border-collapse:collapse; font-size:13px; margin-top:10px; }
th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--linha); } th { color:var(--tinta2); font-weight:600; }
td.n { text-align:right; font-variant-numeric:tabular-nums; }
footer { margin-top:36px; color:var(--tinta2); font-size:12px; border-top:1px solid var(--linha); padding-top:14px; }
footer p { margin:4px 0; } code { color:#d5dae2; }
@media (max-width:760px) { .lin { grid-template-columns:1fr 84px 96px; } .lin .trilho { grid-column:1 / -1; grid-row:2; } .lin .m { display:none; } }
"""


def e(t):
    return html.escape(str(t), quote=True)


def selo(faixa):
    return f'<span class="selo {faixa}"><i aria-hidden="true">{ICONE[faixa]}</i>{e(habitos.ROTULO_FAIXA[faixa])}</span>'


def _delta(agora, antes, dias):
    if antes is None:
        return ""
    d = agora - antes
    if d == 0:
        return f"igual aos {dias} dias anteriores"
    return f"{'▲ +' if d > 0 else '▼ '}{d} sobre os {dias} dias anteriores"


def montar(r, versao=""):
    """HTML completo a partir do resumo de habitos.resumo()."""
    escopo = (f"projeto {r['projeto']}" if r["projeto"] else "todos os projetos") + (f", conta {r['conta']}" if r["conta"] else "")
    limite = f"{r['limite_contexto'] // 1000} mil"
    nome = lambda m: m["nome"].replace("acima do limite", f"acima de {limite}")
    if r["total_antes"] is not None:
        comp = _delta(r["total"], r["total_antes"], r["dias"])
    elif r["compara_em"]:
        comp = f"Comparação com os {r['dias']} dias anteriores a partir de {r['compara_em']} (ainda falta histórico)."
    else:
        comp = ""
    p = [f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>LLMhabits: hábitos de uso</title>
<style>{CSS}</style></head><body><main>
<h1><b>LLM</b>habits · hábitos de uso do Claude Code</h1>
<p class="sub">Últimos {r['dias']} dias · {e(escopo)} · {r['sessoes']} sessões · execuções automáticas fora da conta</p>
<div class="heroi"><div class="num">{r['total']}</div>
<div><div class="rot">Nota geral, de 0 a 100</div>{selo(r['faixa'])}<div class="rot">{e(comp)}</div></div></div>
<h2>Por dimensão</h2><div class="cartoes">"""]
    for d in r["dimensoes"]:
        mini = _delta(d["nota"], d["antes"], r["dias"]) if d["antes"] is not None else ""
        p.append(f'<div class="cartao"><div class="nome">{e(d["nome"])}</div><div class="num">{d["nota"]}</div>'
                 f'{selo(d["faixa"])}<div class="mini">{e(mini)}</div></div>')
    p.append('</div><h2>O que fazer agora</h2>')
    if r["fazer"]:
        for m in r["fazer"]:
            p.append(f'<div class="fazer"><b>{e(nome(m))}</b><span class="fig">{e(m["valor_fmt"])} · meta {e(m["meta_fmt"])}</span>'
                     f'<p>{e(m["dica"])}</p></div>')
    else:
        p.append('<p class="sub">Nenhuma métrica pede ação agora.</p>')
    p.append('<h2>Métricas</h2><p class="sub">A barra mostra a nota da métrica (0 a 100): quanto do alvo foi atingido. '
             'Passe o cursor ou navegue com Tab para ver o detalhe.</p>')
    for d in r["dimensoes"]:
        p.append(f'<h3>{e(d["nome"])}</h3>')
        for m in (x for x in r["metricas"] if x["dimensao"] == d["id"]):
            det = f'Nota {m["nota"]} de 100 · valor {m["valor_fmt"]} · meta {m["meta_fmt"]} · fonte da meta: {m["fonte"]}'
            p.append(f'<div class="lin {m["faixa"]}" tabindex="0"><div>{e(nome(m))}</div>'
                     f'<div class="trilho" role="img" aria-label="{e(det)}"><div class="fundo"></div>'
                     f'<div class="cheio" style="width:{max(m["nota"], 2)}%"></div></div>'
                     f'<div class="v">{e(m["valor_fmt"])}</div><div class="m">meta {e(m["meta_fmt"])}</div>{selo(m["faixa"])}'
                     f'<span class="dica">{e(det)}{" · " + e(m["dica"]) if m["dica"] else ""}</span></div>')
    nomes = {d["id"]: d["nome"] for d in r["dimensoes"]}
    p.append('<details><summary>Ver como tabela</summary><table><thead><tr><th>Dimensão</th><th>Métrica</th><th>Valor</th>'
             '<th>Meta</th><th>Nota</th><th>Situação</th><th>Fonte da meta</th></tr></thead><tbody>')
    for m in r["metricas"]:
        p.append(f'<tr><td>{e(nomes.get(m["dimensao"], m["dimensao"]))}</td><td>{e(nome(m))}</td><td class="n">{e(m["valor_fmt"])}</td>'
                 f'<td class="n">{e(m["meta_fmt"])}</td><td class="n">{m["nota"]}</td><td>{e(habitos.ROTULO_FAIXA[m["faixa"]])}</td>'
                 f'<td>{e(m["fonte"])}</td></tr>')
    p.append(f"""</tbody></table></details>
<footer><p>Tudo fica nesta máquina: o LLMhabits lê as conversas locais do Claude Code e não envia nada. Não é avaliação de desempenho; é um espelho para você.</p>
<p>Não medidos: {e(r['nao_medidos'])}.</p>
<p>Custo é o valor equivalente pela tabela da API; na assinatura serve só para comparar volume.</p>
<p>Metas e pesos: <code>metas.json</code> do plugin; ajuste local em <code>~/.claude/llmhabits/metas.json</code>.</p>
<p>Gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')} · LLMhabits {e(versao)} · github.com/felipehsd1603/LLMhabits</p></footer>
</main></body></html>""")
    return "".join(p)


def versao_plugin():
    try:
        with open(os.path.join(comum.RAIZ_PLUGIN, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            return json.load(f).get("version", "")
    except (OSError, ValueError):
        return ""


def gerar(dias=30, projeto=None, conta=None, saida=None, db=None, coletar_antes=False):
    """Grava a pagina e devolve o caminho; None se nao houve uso no periodo."""
    con = habitos.abrir_banco(db, coletar_antes)
    try:
        r = habitos.resumo(con, dias, projeto, conta)
    finally:
        con.close()
    if r is None:
        return None
    saida = saida or os.path.join(comum.pasta_dados(), "painel.html")
    os.makedirs(os.path.dirname(os.path.abspath(saida)), exist_ok=True)
    with open(saida, "w", encoding="utf-8") as f:
        f.write(montar(r, versao_plugin()))
    return saida


def main():
    ap = argparse.ArgumentParser(description="Página local de hábitos de uso (LLMhabits).")
    ap.add_argument("--dias", type=int, default=30)
    ap.add_argument("--projeto")
    ap.add_argument("--conta")
    ap.add_argument("--saida", help="arquivo HTML (padrão ~/.claude/llmhabits/painel.html)")
    ap.add_argument("--coletar", action="store_true", help="atualiza o banco antes de gerar")
    ap.add_argument("--abrir", action="store_true", help="abre a página no navegador")
    ap.add_argument("--db", default=None)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    arq = gerar(a.dias, a.projeto, a.conta, a.saida, a.db, a.coletar)
    if arq is None:
        print(f"Sem uso registrado nos últimos {a.dias} dias para esse filtro.")
        return
    print(f"Página gerada: {arq}")
    if a.abrir:
        webbrowser.open(Path(arq).resolve().as_uri())


if __name__ == "__main__":
    main()
