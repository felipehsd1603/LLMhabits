# Histórico de versões

## 0.1.0 (03/12/2026)

Primeira versão pública.

- Coleta local e incremental do uso do Claude Code, em todos os projetos, ao fim de cada resposta.
- Comando `/llmhabits`: nota geral, nota por dimensão (Contexto, Alcance, Autonomia, Constância, Entrega) e o que fazer para cada métrica que pede ação.
- Comando `/llmhabits painel`: página local com as mesmas informações.
- Aviso de conversa longa a partir de 300 mil tokens de contexto.
- Execuções automáticas fora da nota: pasta temporária, variável `LLMHABITS_IGNORAR` e lista em `ignorar.txt`.
- Metas e pesos em `metas.json`, com ajuste local por máquina.
- Comparação com o período anterior, exibida só quando o histórico cobre o período inteiro.

Limites conhecidos:

- Testado em Windows, com o Claude Code no VS Code e no terminal. Falta testar em macOS, Linux e na aba Code do Claude Desktop.
