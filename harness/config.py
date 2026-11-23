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