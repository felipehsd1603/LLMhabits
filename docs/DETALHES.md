# LLMhabits: documentação completa

Guia rápido: [README](../README.md).

Plugin do Claude Code que mede os seus hábitos de uso e diz o que melhorar. Ele lê as conversas que o Claude Code já grava na sua máquina, em todos os projetos, e calcula uma nota de 0 a 100. **Não é avaliação de desempenho.**

A ideia: quem usa a mesma ferramenta rende diferente por causa do hábito, e o hábito aparece na telemetria das sessões (tokens, ferramentas, horários).

## Sumário

- [O que você recebe](#o-que-você-recebe)
- [Instalação](#instalação)
- [Uso](#uso)
- [Como a nota é calculada](#como-a-nota-é-calculada)
- [Métricas](#métricas)
- [Privacidade](#privacidade)
- [Execuções automáticas ficam fora da nota](#execuções-automáticas-ficam-fora-da-nota)
- [Configuração](#configuração)
- [Arquitetura](#arquitetura)
- [Testes e desenvolvimento](#testes-e-desenvolvimento)
- [Limites desta versão](#limites-desta-versão)
- [Solução de problemas](#solução-de-problemas)

## O que você recebe

- **`/llmhabits`**: a nota geral, a nota de cada dimensão e o que fazer para cada métrica que está pedindo ação.
- **`/llmhabits painel`**: a mesma leitura numa página local, com a barra de cada métrica.
- **Aviso de conversa longa**: quando a conversa passa de 300 mil tokens de contexto, e de novo a cada 100 mil a mais, aparece um lembrete para abrir conversa nova ou usar `/compact`. O aviso aparece só para você; não entra no contexto do modelo.
- **Coleta automática**: ao fim de cada resposta, em segundo plano.

Na lista de comandos, o nome completo aparece como `/llmhabits:llmhabits`.

![Exemplo da página do LLMhabits, com dados fictícios](painel_exemplo.png)

## Instalação

Requisitos: Claude Code e Python 3.9 ou mais novo no PATH (`python3` ou `python`). Só biblioteca padrão.

```
claude plugin marketplace add felipehsd1603/LLMhabits
claude plugin install llmhabits@llmhabits
```

Para experimentar sem instalar:

```
git clone https://github.com/felipehsd1603/LLMhabits
claude --plugin-dir LLMhabits
```

Atualizar: `claude plugin marketplace update llmhabits` e `claude plugin update llmhabits@llmhabits`.
Remover: `claude plugin uninstall llmhabits@llmhabits` e `claude plugin marketplace remove llmhabits`. Os dados ficam em `~/.claude/llmhabits/` até você apagar a pasta.

**Claude Desktop:** o LLMhabits mede só o Claude Code, que no Desktop fica na aba Code. As abas Chat e Cowork não entram.

A primeira coleta lê todas as conversas guardadas e pode levar cerca de um minuto. As seguintes leem só o que mudou.

## Uso

```
/llmhabits                      nota dos últimos 30 dias, todos os projetos
/llmhabits --dias 7             outro período
/llmhabits --projeto MeuProjeto só um projeto (nome da pasta)
/llmhabits --conta exemplo.com  só uma conta (domínio do e-mail ou rótulo dado)
/llmhabits painel               abre a página local (aceita os mesmos filtros)
```

Exemplo de saída (dados fictícios):

```
LLMhabits: hábitos de uso do Claude Code (últimos 30 dias, todos os projetos, 42 sessões)
Nota geral: 71 (atenção). Nos 30 dias anteriores: 64 (+7).
Contexto 62 | Alcance 85 | Autonomia 78 | Constância 70 | Entrega 66

O que fazer agora
- Sessões com menos de 1 h: 52% (meta ≥ 80%). Uma tarefa por conversa: anote o próximo passo e recomece com o contexto limpo.

Métricas
...
```

Os scripts também rodam direto no terminal:

```
python -I scripts/habitos.py --coletar          # mesma saída do /llmhabits
python -I scripts/habitos.py --json             # resultado em JSON
python -I scripts/painel.py --coletar --abrir   # gera e abre a página
python -I scripts/coletar.py                    # só atualiza o banco
```

| Script | Opções |
|---|---|
| `habitos.py` | `--dias N`, `--projeto NOME`, `--conta ROTULO`, `--json`, `--coletar`, `--db ARQ` |
| `painel.py` | `--dias N`, `--projeto NOME`, `--conta ROTULO`, `--saida ARQ`, `--coletar`, `--abrir`, `--db ARQ` |
| `coletar.py` | `--quieto`, `--raiz DIR`, `--db ARQ`, `--rotular PREFIXO_CONTA ROTULO` |

## Como a nota é calculada

| Dimensão | O que observa | Peso |
|---|---|---|
| Contexto | Cache reaproveitado, conversas curtas, leitura de trechos em vez de arquivos inteiros | 20 |
| Alcance | Variedade de ferramentas, subagentes e skills | 20 |
| Autonomia | Se o agente lê antes de editar | 25 |
| Constância | Regularidade do uso | 15 |
| Entrega | Custo por sessão, erros de ferramenta e trabalho em paralelo | 20 |

1. Cada métrica é medida no período (padrão: últimos 30 dias, todos os projetos).
2. A métrica ganha nota de 0 a 100 conforme a distância até a meta:
   - maior é melhor: `min(100, 100 × valor / meta)`;
   - menor é melhor: `100` se `valor ≤ meta`, senão `100 × meta / valor`.
3. A nota da dimensão é a média das métricas dela. A nota geral é a média das dimensões, ponderada pelos pesos.
4. Situação: **no alvo** (80 ou mais), **atenção** (60 a 79), **agir** (abaixo de 60). "O que fazer agora" lista as métricas em **agir**.

A comparação com o período anterior só aparece quando há histórico suficiente (o dobro do período). O Claude Code apaga conversas antigas; sem esse cuidado, a comparação sairia errada. Enquanto falta histórico, a saída diz a partir de quando a comparação vai aparecer.

## Métricas

Bases: **contexto de uma resposta** = entrada + gravação de cache (5 min e 1 h) + leitura de cache. **Sessão** = uma conversa. **Ferramentas** = cada chamada de ferramenta, inclusive de subagentes.

| Dimensão | Métrica | Como é medida | Meta |
|---|---|---|---|
| Contexto | Reaproveitamento de cache | Leitura de cache ÷ contexto total | ≥ 50% |
| Contexto | Respostas com contexto acima do limite | % das respostas da conversa principal acima de 300 mil tokens | ≤ 20% |
| Contexto | Sessões com menos de 1 h | % das sessões com duração abaixo de 1 hora | ≥ 80% |
| Contexto | Leitura direcionada | Read + Grep + Glob ÷ todas as chamadas de ferramenta | ≥ 40% |
| Contexto | Saída sobre entrada | Tokens de saída ÷ contexto total | ≥ 1,8% |
| Alcance | Ferramentas distintas usadas | Nomes de ferramenta diferentes no período | ≥ 10 |
| Alcance | Sessões com subagente | % das sessões que chamaram `Agent`/`Task` | ≥ 20% |
| Alcance | Sessões com skill | % das sessões que chamaram `Skill` | ≥ 10% |
| Autonomia | Leituras por edição | Read/Grep/Glob ÷ Edit/Write/MultiEdit/NotebookEdit | ≥ 2,9x |
| Constância | Dias ativos no período | Dias com sessão ÷ dias do período | ≥ 70% |
| Constância | Sequência atual de dias | Dias seguidos com uso até hoje (ou até ontem) | ≥ 5 |
| Entrega | Custo equivalente por sessão | Custo total ÷ sessões, em US$ pela tabela da API | ≤ US$ 5 |
| Entrega | Erro de ferramenta | Chamadas com erro ÷ todas as chamadas | ≤ 5% |
| Entrega | Pico médio de sessões simultâneas por dia | Média, entre os dias com uso, do maior número de sessões abertas ao mesmo tempo | ≥ 3 |

As metas são pontos de partida definidos pelo autor. Cada métrica tem uma dica em [metas.json](../metas.json), mostrada quando ela está em **agir**.

Não medidos: interrupções, mensagens do usuário por resposta, nível de permissão e edições do arquivo de instruções. As conversas não trazem esses dados de forma confiável.

## Privacidade

- Tudo roda e fica na sua máquina, em `~/.claude/llmhabits/`. O plugin não usa rede.
- O banco guarda números: tokens, nome das ferramentas usadas, horários, nome da pasta do projeto, id e domínio do e-mail da conta, e custo equivalente. **Não guarda o texto das conversas nem o título delas.**
- A saída do `/llmhabits` aparece na conversa como a de qualquer comando: são só números agregados.
- Para apagar tudo, apague a pasta `~/.claude/llmhabits/`.

| Arquivo | Conteúdo |
|---|---|
| `llmhabits.db` | Banco SQLite |
| `painel.html` | Última página gerada |
| `aviso_contexto.json` | Último nível de aviso de conversa longa por sessão |
| `ignorar.txt` | Sessões fora da nota (opcional) |
| `metas.json` | Ajustes locais (opcional) |

## Execuções automáticas ficam fora da nota

Rodadas automáticas (testes, avaliações, scripts que chamam `claude -p`) não são hábito seu e distorcem a nota. Três regras tiram essas sessões da conta:

1. Sessão que roda em pasta temporária do sistema (`/tmp`, `AppData/Local/Temp`, `/var/folders`...) é ignorada sozinha.
2. Execução com a variável de ambiente `LLMHABITS_IGNORAR=1` marca a própria sessão como ignorada (na abertura e no fim de cada resposta).
3. O arquivo `~/.claude/llmhabits/ignorar.txt` aceita ids de sessão, um por linha (`#` comenta). O id é o nome do arquivo `.jsonl` da conversa.

Sessão automática que roda na pasta de um projeto e sem a variável entra na conta até ser listada no `ignorar.txt`.

## Configuração

Para ajustar só na sua máquina, sem editar o plugin, crie `~/.claude/llmhabits/metas.json`. Só as chaves informadas mudam:

```json
{
  "metas": { "sessoes_curtas": 70 },
  "pesos": { "constancia": 10 },
  "faixas": { "verde": 85, "amarelo": 65 },
  "aviso_contexto": { "limiar": 250000, "passo": 50000 }
}
```

Ids das métricas: `cache`, `contexto_longo`, `sessoes_curtas`, `leitura_direcionada`, `saida_entrada`, `ferramentas_distintas`, `sessoes_subagente`, `sessoes_skill`, `leitura_por_edicao`, `dias_ativos`, `sequencia_dias`, `custo_sessao`, `erro_ferramenta`, `sessoes_simultaneas`. Meta ajustada aparece com fonte "local".

**Várias contas:** cada sessão é ligada à conta logada, rotulada pelo domínio do e-mail. Para dar um nome: `python -I scripts/coletar.py --rotular <início do id da conta> Trabalho`, depois `/llmhabits --conta Trabalho`.

| Variável de ambiente | Efeito |
|---|---|
| `LLMHABITS_IGNORAR` | A sessão fica fora da nota |
| `LLMHABITS_HOME` | Troca a pasta de dados (usada nos testes) |

## Arquitetura

```
~/.claude/projects/*.jsonl ──(Stop, async)──> coletar.py ──> llmhabits.db (SQLite)
                                                                 │
                          metas.json, precos.json ──> habitos.py ┴──> /llmhabits (texto)
                                                          └──> painel.py ──> painel.html
SessionStart / Stop ──> gancho.py (ignorar + aviso de conversa longa)
```

| Arquivo | Papel |
|---|---|
| `.claude-plugin/plugin.json` | Manifesto e hooks |
| `.claude-plugin/marketplace.json` | Marketplace `llmhabits` (o próprio repositório) |
| `commands/llmhabits.md` | Comando `/llmhabits` (só pode rodar `python`) |
| `scripts/comum.py` | Caminhos, metas com ajuste local, regra de pasta temporária, `ignorar.txt` |
| `scripts/coletar.py` | Coleta incremental para o SQLite |
| `scripts/habitos.py` | Métricas, notas, faixas, comparação, saída texto/JSON |
| `scripts/painel.py` | Página HTML local |
| `scripts/gancho.py` | Gancho de abertura e de fim de resposta |

**Hooks:** `SessionStart` e `Stop` rodam `gancho.py` (15 s); `Stop` também roda `coletar.py --quieto` em modo assíncrono (300 s). Todos tentam `python3` e depois `python`, terminam com `|| true` e engolem exceções: **nunca atrapalham a conversa**.

**Coleta:** lê conversas principais e de subagentes; é incremental (tamanho e data de cada arquivo); a mesma resposta aparece em várias linhas do `.jsonl` e é gravada uma vez só (chave `message.id`); uma trava impede duas coletas ao mesmo tempo (trava com mais de 30 min é descartada).

**Banco:** tabelas `arquivos`, `respostas` (tokens por tipo, modelo, custo), `ferramentas` (nome, erro), `sessoes` (projeto, início, fim, conta, automática) e `contas` (domínio, rótulo).

**Custo** (US$ por milhão de tokens, [precos.json](../precos.json)): entrada × preço + gravação de cache 5 min × preço × 1,25 + gravação 1 h × preço × 2 + leitura de cache × preço de leitura + saída × preço de saída. O modelo é casado pelo prefixo mais longo; o modo fast usa os preços `fast`. É o valor equivalente pela tabela da API; na assinatura, serve só para comparar volume.

## Testes e desenvolvimento

```
python -I tests/test_llmhabits.py
claude plugin validate .
```

Os testes não chamam o Claude nem leem as suas conversas: usam conversas sintéticas numa pasta temporária.

Nova versão: atualize a versão em `.claude-plugin/plugin.json` e `.claude-plugin/marketplace.json` (iguais), registre no [CHANGELOG](../CHANGELOG.md) e rode os testes.

Convenções: só biblioteca padrão, nada de rede, ganchos nunca quebram a conversa, nada de conteúdo de conversa no banco.

## Limites desta versão

- Só mede o Claude Code.
- Não mede interrupções, mensagens do usuário por resposta, nível de permissão nem edições do arquivo de instruções.
- O custo é equivalente pela tabela da API, não a fatura.
- Sem visão de equipe: cada pessoa vê só os próprios números.
- Testado em Windows (terminal e VS Code). Falta testar em macOS, Linux e na aba Code do Claude Desktop.

## Solução de problemas

| Sintoma | O que fazer |
|---|---|
| "precisa do Python 3.9 ou mais novo no PATH" | Instale o Python e confira `python3 --version` ou `python --version` |
| Primeira execução demorada | Normal: a primeira coleta lê todas as conversas |
| "Outra coleta em andamento; saindo." | Aguarde alguns segundos e rode de novo |
| "Sem uso registrado nos últimos N dias" | Confira `--projeto` e `--conta`; aumente `--dias` |
| Painel não abre | Abra `~/.claude/llmhabits/painel.html` manualmente |
