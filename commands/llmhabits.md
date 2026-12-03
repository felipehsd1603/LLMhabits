---
description: Mostra a nota de hábitos de uso do Claude Code (LLMhabits) e o que melhorar. Com "painel", abre a página local.
argument-hint: "[painel] [--dias N] [--projeto NOME] [--conta ROTULO]"
allowed-tools: Bash(python3:*), Bash(python:*)
---

Argumentos recebidos: `$ARGUMENTS`

Faça só o que está abaixo e pare.

1. Se os argumentos começam com `painel`, rode o comando a seguir, repassando os demais argumentos, e diga em uma linha onde a página foi gravada:

   `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/painel.py" --coletar --abrir`

2. Caso contrário, rode o comando a seguir com os argumentos recebidos e mostre a saída **como veio**, num bloco de código, sem resumir, sem reordenar e sem acrescentar análise:

   `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/habitos.py" --coletar`

Se `python3` não existir na máquina, use `python` no lugar. Se nenhum dos dois existir, diga que o LLMhabits precisa do Python 3.9 ou mais novo no PATH e pare.

Não leia o banco nem os arquivos de conversa por conta própria. Ao final do caso 2, lembre em uma linha que `/llmhabits painel` abre a página com o detalhe.
