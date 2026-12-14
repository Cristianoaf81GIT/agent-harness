"""Configuração de tempo de execução para o harness.

Cada capítulo do curso adiciona suas constantes aqui à medida que você o implementa
(orçamento de passos, timeouts de ferramentas, limites de contexto, ...). MODEL é a
constante da qual todo capítulo depende, então ela lê o id do modelo do provedor
a partir do ambiente em vez de codificá-lo.

Observação: a implementação de referência em ``harness-course-build`` envia uma
versão mais completa deste arquivo. Ao copiá-lo, mantenha MODEL apontando para
o id do modelo do seu provedor -- ``openai/gpt-oss-120b`` para o Groq -- ou
deixe-o lendo ``get_model()`` para que ``LLM_MODEL`` no .env continue funcionando.
"""

from harness.llm import get_model

MODEL: str = get_model()

# -- Limites do loop ReAct --
# Número máximo de rodadas de chamadas de ferramentas por turno do usuário. Ao atingir,
# o harness força o modelo a resumir o que fez e devolver o controle para o
# usuário. Veja a Lição 4.4 para o design e o comportamento do loop.
STEP_BUDGET: int = 25


# -- Timeouts das ferramentas (segundos) --
# Timeouts de execução por comando. Mais longo para bash (cobre trabalho real como
# instalações) do que para git (que deve ser sempre rápido em um repositório local).
BASH_TIMEOUT: int = 60
GIT_TIMEOUT: int = 10


# -- Política de comandos do bash --
# Lista de permissão de comandos permitidos (comparada com o primeiro token de
# cada segmento da cadeia). Vazia = permissivo.
ALLOW_LIST: set[str] = set()

# Lista de negação de comandos proibidos. Vazia = sem negações.
# Precedência: a negação vence em caso de conflito. Veja a Lição 4.5.
DENY_LIST: set[str] = set()

# -- Configuração do sandbox --
# A imagem Docker usada pela ferramenta bash conteinerizada.
SANDBOX_IMAGE: str = "python:3.11-slim"

# Onde o workspace é montado dentro do contêiner. Todos os comandos bash
# enxergam este caminho como seu diretório de trabalho. Montado via bind a partir do
# diretório workspace/ do host, então arquivos escritos aqui também aparecem no host.
SANDBOX_WORKSPACE_PATH: str = "/workspace"

# Quanto tempo esperar o contêiner atingir o estado "running" após a
# criação. Se o Docker demorar mais que isso, algo está errado
# (imagem ainda não baixada, daemon lento etc.) e falhamos de forma explícita.
SANDBOX_STARTUP_TIMEOUT: int = 30

# Prefixo para nomes de contêineres. Usado para identificar nossos contêineres ao
# limpar órfãos de sessões anteriores na inicialização.
SANDBOX_CONTAINER_PREFIX: str = "agent-harness-"
