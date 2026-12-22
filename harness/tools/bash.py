"""Ferramenta Bash: a meta-ferramenta que dá ao agente acesso ao shell."""

from harness.config import ALLOW_LIST, DENY_LIST
from harness.sandbox import Sandbox
from harness.tools.registry import tool

# Referência do sandbox no nível do módulo. Definida uma vez na inicialização pelo agent.py via
# set_sandbox(). A ferramenta bash lê isso no momento da chamada. Este é o
# menor passo acima de hardcoding — quem chama (agent.py) constrói a
# dependência; o módulo que precisa dela a aceita no momento da configuração.
_sandbox: Sandbox | None = None


def set_sandbox(sb: Sandbox) -> None:
    """Chamado pelo agent.py na inicialização para conectar o sandbox a este módulo."""
    global _sandbox
    _sandbox = sb


# Caracteres que separam comandos encadeados no bash. Verificamos o primeiro
# token de cada segmento, então `pip install foo && rm -rf /` faz com que tanto
# `pip` quanto `rm` sejam verificados, não apenas `pip`.
_CHAIN_SEPARATORS = ("&&", "||", ";", "|")


def _first_token(segment: str) -> str:
    """Retorna o primeiro token separado por espaço em branco de um segmento de comando."""
    segment = segment.strip()
    if not segment:
        return ""
    return segment.split()[0]


def _segments(command: str) -> list[str]:
    """Divide um comando shell nos separadores de encadeamento em seus segmentos.

    Este é um auxiliar de verificação do primeiro token, não um parser completo
    de shell. Ele não captura todos os casos extremos (crases, $(...), aspas
    complexas), mas lida com os padrões comuns de encadeamento.
    """
    segments = [command]
    for sep in _CHAIN_SEPARATORS:
        segments = [piece for seg in segments for piece in seg.split(sep)]
    return segments


def _check_policy(command: str) -> str | None:
    """Verifica o comando em relação à lista de permissões e à lista de negação.

    Retorna None se o comando for permitido, ou uma string de erro caso contrário.
    A lista de negação vence em caso de conflito — um comando nas duas listas é rejeitado.
    """
    # Etapa 1: extrair o primeiro token de cada segmento encadeado.
    tokens = [_first_token(s) for s in _segments(command)]
    tokens = [t for t in tokens if t]  # descartar segmentos vazios

    # Etapa 2: verificar primeiro a lista de negação (negação vence).
    if DENY_LIST:
        for token in tokens:
            if token in DENY_LIST:
                return (
                    f"[policy] '{token}' está na lista de negação — recusando executar."
                )

    # Etapa 3: verificar a lista de permissões (vazia = permissiva, então pular quando vazia).
    if ALLOW_LIST:
        for token in tokens:
            if token not in ALLOW_LIST:
                return (
                    f"[policy] '{token}' não está na lista de permissões — "
                    f"recusando executar. A lista de permissões atualmente permite: "
                    f"{', '.join(sorted(ALLOW_LIST))}."
                )

    return None


def _combine_output(stdout: str, stderr: str) -> str:
    """Combina stdout e stderr em uma única string para o modelo.

    stdout vem primeiro (geralmente a saída principal). stderr é anexado
    quando não está vazio, com um marcador para que o modelo possa distingui-los
    sem que precisemos estruturar o retorno como um dicionário.
    """
    # Etapa 1: normalizar espaços em branco em ambos os fluxos.
    stdout = stdout.strip()
    stderr = stderr.strip()

    # Etapa 2: retornar apenas o que não estiver vazio; adicionar um marcador entre eles
    # para que o modelo possa distinguir o fluxo de saída do fluxo de erro.
    if stdout and stderr:
        return f"{stdout}\n--- stderr ---\n{stderr}"
    return stdout or stderr


@tool
def bash(command: str) -> str:
    """Executa um comando bash no workspace e retorna sua saída combinada.

    O comando roda com o workspace como diretório de trabalho. A interpretação
    completa do shell é aplicada — pipes, redirecionamentos, expansão de variáveis
    e encadeamento de comandos funcionam como em um terminal real.

    Use bash para qualquer coisa que as ferramentas de sistema de arquivos ou git
    não cubram: executar scripts, invocar utilitários do sistema (grep, find, curl,
    wc, sort), instalar pacotes (pip install ...) ou executar código que o agente
    escreveu em um arquivo (python script.py, node script.js).

    Retorna stdout seguido de stderr (quando não vazio). Códigos de saída
    diferentes de 0 são expostos com um prefixo [bash exit N] para que o modelo
    possa reconhecer falhas e se recuperar.

    Os comandos estão sujeitos à política de lista de permissões e lista de negação
    definida no topo deste módulo. Se a política recusar um comando, um erro é
    retornado em vez de executá-lo.
    """

    # Etapa 1: verificação de política antes de tocar no sandbox. Rejeição rápida —
    # sem trabalho de contêiner, sem efeitos colaterais.
    policy_error = _check_policy(command)
    if policy_error:
        return policy_error

    # Etapa 2: falhar de forma explícita se o sandbox não foi conectado. Isso não
    # deveria acontecer no uso normal — agent.py chama set_sandbox() na inicialização —
    # mas se acontecer, a mensagem de erro explica o que deu errado.
    if _sandbox is None:
        return (
            "[bash error] Sandbox não inicializado. Isso é um bug do harness; "
            "agent.py deveria ter chamado set_sandbox() na inicialização."
        )

    # Etapa 3: pedir ao sandbox para executar. Retorna (exit_code, stdout, stderr).
    exit_code, stdout, stderr = _sandbox.execute(command)

    # Etapa 4: combinar a saída. Mesmo auxiliar _combine_output de antes.
    output = _combine_output(stdout, stderr) or "(sem saída)"

    # Etapa 5: expor código de saída diferente de zero com o prefixo [bash exit N].
    if exit_code != 0:
        return f"[bash exit {exit_code}] {output}"

    return output
