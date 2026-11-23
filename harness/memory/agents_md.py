"""Memória entre sessões: o padrão AGENTS.md.

O harness lê o AGENTS.md do workspace no início da sessão e
injeta seu conteúdo como uma segunda mensagem de sistema. O agente usa sua
ferramenta `write` existente para atualizar o arquivo à medida que aprende.
"""

from harness.tools.filesystem import WORKSPACE

# O único arquivo de memória do workspace.
AGENTS_MD_PATH = WORKSPACE / "AGENTS.md"


# O template escrito quando AGENTS.md ainda não existe. Os títulos das seções
# e as dicas inline servem de orientação para o modelo — tanto na leitura (ele
# sabe para que serve cada seção) quanto na escrita (ele sabe que tipo de
# conteúdo pertence aonde).
AGENTS_MD_TEMPLATE = """\
# Project Memory

> This file is the agent's durable memory across sessions. The harness
> loads it at the start of every session. Update it whenever you learn
> something worth remembering for future sessions.

## Project context
(What is this project? What does it do? Who is it for?)

## Conventions
(Code style, naming patterns, libraries used, tool preferences.)

## Decisions
(Choices that have been made and the reasoning behind them.)

## Gotchas
(Things to remember about this codebase that might trip up future
sessions — quirks, non-obvious dependencies, common mistakes.)

## Active tasks
(What's currently being worked on. Clear entries when work completes.)
"""


def load_agents_md() -> str:
    """Lê o AGENTS.md do workspace, criando-o a partir de um template se estiver ausente.

    Retorna o conteúdo completo do arquivo como uma string, pronto para ser usado como
    o conteúdo de uma mensagem de sistema.
    """
    # Passo 1: garante que o arquivo exista. Se não existir, escreve o template — esta é
    # a restrição rígida que garante que o agente nunca veja um estado de memória ausente.
    # Paralelo ao auto-init do git em 3.3.
    if not AGENTS_MD_PATH.exists():
        AGENTS_MD_PATH.write_text(AGENTS_MD_TEMPLATE)

    # Passo 2: lê e retorna o conteúdo. O harness o envolverá em uma
    # mensagem de sistema antes de enviar ao modelo.
    return AGENTS_MD_PATH.read_text()