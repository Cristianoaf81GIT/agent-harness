"""Ferramenta Bash: a meta-ferramenta que dá ao agente acesso ao shell."""

import subprocess

from harness.tools.filesystem import WORKSPACE
from harness.tools.registry import tool

# Tempo limite por comando. Maior que os 10s do git porque o bash cobre trabalho
# real (instalações, chamadas de rede, execução de scripts) que legitimamente
# leva de 30 a 60 segundos.
BASH_TIMEOUT = 60

# Lista de permissões de comandos permitidos (comparada com o primeiro token de
# cada segmento encadeado). Vazia = permissiva: qualquer comando que não esteja
# na lista de negação é permitido. Preencha isto para restringir o agente a um
# conjunto conhecido de ferramentas.
ALLOW_LIST: set[str] = {
    "pip",
    "python",
    "python3",
    "ls",
    "cat",
    "wc",
    "grep",
    "find",
    "head",
    "tail",
    "which",
    "echo",
    "pwd",
    "git",
}

# Lista de negação de comandos proibidos (comparada com o primeiro token de
# cada segmento encadeado). Vazia = sem negações. Preencha isto para bloquear
# comandos perigosos específicos mesmo em uma configuração permissiva.
#
# Precedência: DENY_LIST vence em caso de conflito. Se um comando estiver nas duas
# listas, ele é rejeitado. Esse comportamento de "falhar fechado" corresponde aos
# padrões de política de segurança de produção (AWS IAM, firewalls, SELinux etc.).
DENY_LIST: set[str] = {"rm", "sudo", "dd", "mkfs", "mv"}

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
                return f"[policy] '{token}' is on the deny-list — refusing to run."

    # Etapa 3: verificar a lista de permissões (vazia = permissiva, então pular quando vazia).
    if ALLOW_LIST:
        for token in tokens:
            if token not in ALLOW_LIST:
                return (
                    f"[policy] '{token}' is not on the allow-list — "
                    f"refusing to run. Allow-list currently permits: "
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

    O comando é executado com o workspace como diretório de trabalho. A
    interpretação completa do shell é aplicada — pipes, redirecionamentos,
    expansão de variáveis e encadeamento de comandos funcionam como em um
    terminal real.

    Use bash para qualquer coisa que as ferramentas de sistema de arquivos ou git
    não cubram: executar scripts, invocar utilitários do sistema (grep, find,
    curl, wc, sort), instalar pacotes (pip install ...) ou executar código que o
    agente escreveu em um arquivo (python script.py, node script.js).

    Retorna stdout seguido de stderr (quando não vazio). Códigos de saída
    diferentes de 0 são expostos com um prefixo [bash exit N] para que o modelo
    possa reconhecer falhas e se recuperar.

    Os comandos estão sujeitos à política de lista de permissões e lista de
    negação definida no topo deste módulo. Se a política recusar um comando,
    um erro é retornado em vez de executá-lo.
    """

    # Verificação de política antes de tocar no subprocess. Rejeição rápida —
    # nenhum shell invocado, nenhum efeito colateral, apenas a string de erro
    # retornada ao modelo para que ele possa construir um comando diferente.
    policy_error = _check_policy(command)
    if policy_error:
        return policy_error

    try:
        # Etapa 1: executar o comando com o workspace como diretório de trabalho.
        result = subprocess.run(
            command,
            shell=True,
            cwd=WORKSPACE,
            capture_output=True,
            text=True,
            timeout=BASH_TIMEOUT,
            check=False,  # saídas diferentes de zero são expostas como texto, não lançadas
        )
    except subprocess.TimeoutExpired:
        # Etapa 2a: em caso de timeout, informar explicitamente ao modelo o que
        # aconteceu e qual deve ser seu próximo passo.
        return (
            f"[bash timeout after {BASH_TIMEOUT}s] Command was killed. "
            f"If this was expected to take longer, consider running it "
            f"in pieces or breaking the work up."
        )

    # Etapa 2b: montar a saída que o modelo verá.
    output = _combine_output(result.stdout, result.stderr) or "(no output)"

    # Etapa 3: prefixar um marcador de falha em saídas diferentes de zero, para
    # que o modelo possa ver sucesso/falha rapidamente sem analisar códigos de saída.
    if result.returncode != 0:
        return f"[bash exit {result.returncode}] {output}"

    return output
