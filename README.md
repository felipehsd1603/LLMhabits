# LLMhabits

Plugin do Claude Code que mostra **como você usa o Claude Code e o que melhorar**. Dá uma nota de 0 a 100, calculada na sua máquina, a partir das conversas que o próprio Claude Code já grava.

**Não é avaliação de desempenho.** É um espelho para você.

![Exemplo da página, com dados fictícios](docs/painel_exemplo.png)

## Instalar

Você precisa de:

- Claude Code;
- Python 3.9 ou mais novo no PATH (`python3` ou `python`). Só biblioteca padrão; não instala nada.

No terminal, rode:

```
claude plugin marketplace add felipehsd1603/LLMhabits
claude plugin install llmhabits@llmhabits
```

Pronto. Ele passa a funcionar sozinho, em todos os seus projetos.

## Usar

Dentro do Claude Code, digite:

| Comando | O que faz |
|---|---|
| `/llmhabits` | Mostra a sua nota e o que fazer para melhorar |
| `/llmhabits painel` | Abre a página local com o detalhe |
| `/llmhabits --dias 7` | Outro período (padrão: 30 dias) |
| `/llmhabits --projeto MeuProjeto` | Só um projeto (nome da pasta) |

Na primeira vez pode levar cerca de um minuto.

## Ler a nota

| Nota | Situação |
|---|---|
| 80 ou mais | No alvo |
| 60 a 79 | Atenção |
| Abaixo de 60 | Agir: o LLMhabits diz o que fazer |

A nota junta cinco dimensões:

| Dimensão | Pergunta que ela responde |
|---|---|
| Contexto | Você mantém as conversas curtas e o contexto limpo? |
| Alcance | Você usa subagentes e skills? |
| Autonomia | O agente lê antes de editar? |
| Constância | Você usa com regularidade? |
| Entrega | Quanto custa cada sessão, e quantos erros acontecem? |

Ele também avisa quando a conversa passa de 300 mil tokens de contexto, para você abrir uma conversa nova ou usar `/compact`.

## Privacidade

- Tudo fica na pasta `~/.claude/llmhabits/`. O plugin **não usa rede**.
- Guarda só números: tokens, nome das ferramentas usadas, horários e o nome da pasta do projeto. **Não guarda o texto das conversas.**
- Para apagar tudo, apague a pasta `~/.claude/llmhabits/`.

## Perguntas comuns

**Funciona no Claude Desktop?**
Só na aba Code, que é o Claude Code dentro do Desktop. As abas Chat e Cowork não entram.

**Rodo testes automáticos com o Claude. Isso estraga a nota?**
Defina a variável de ambiente `LLMHABITS_IGNORAR=1` nessas execuções. Elas ficam fora da conta.

**Uso assinatura. Por que aparece custo em US$?**
É o valor equivalente pela tabela de preços da API, só para comparar volume. Não é o que você paga.

**Como atualizo?**
`claude plugin marketplace update llmhabits` e depois `claude plugin update llmhabits@llmhabits`.

## Mais detalhes

Veja a [documentação completa](docs/DETALHES.md): como a nota é calculada, as métricas, como ajustar metas, a arquitetura e os limites desta versão.

## Licença

[MIT](LICENSE).
