"""Ferramenta bash: a meta-ferramenta que dá ao agente acesso ao shell.
"""

import subprocess

from harness.tools.filesystem import WORKSPACE
from harness.tools.registry import tool

# Timeout por comando. Mais longo que os 10s do git porque o bash cobre trabalho real
# (instalações, chamadas de rede, execução de scripts) que legitimamente
# leva 30-60 segundos.
BASH_TIMEOUT = 60


def _combine_output(stdout: str, stderr: str) -> str:
    """Combina stdout e stderr em uma única string para o modelo.

    stdout vem primeiro (geralmente a saída primária). stderr é anexado
    quando não vazio com um marcador para que o modelo possa distingui-los
    sem que estruturemos o retorno como um dict.
    """
    # Passo 1: normaliza o espaço em branco em ambos os fluxos.
    stdout = stdout.strip()
    stderr = stderr.strip()

    # Passo 2: retorna apenas o que não está vazio; adiciona um marcador entre eles
    # para que o modelo possa distinguir a saída padrão do fluxo de erro.
    if stdout and stderr:
        return f"{stdout}\n--- stderr ---\n{stderr}"
    return stdout or stderr


@tool
def bash(command: str) -> str:
    """Executa um comando bash no workspace e retorna sua saída combinada.

    O comando executa com o workspace como diretório de trabalho. A interpretação
    completa do shell é aplicada — pipes, redirecionamentos, expansão de variáveis
    e encadeamento de comandos funcionam como em um terminal real.

    Use bash para qualquer coisa que as ferramentas de sistema de arquivos ou git não cubram:
    executar scripts, invocar utilitários do sistema (grep, find, curl, wc, sort),
    instalar pacotes (pip install ...), ou executar código que o agente escreveu
    em um arquivo (python script.py, node script.js).

    Retorna stdout seguido de stderr (quando não vazio). Códigos de saída diferentes
    de 0 são expostos com um prefixo [bash exit N] para que o modelo possa
    reconhecer falhas e se recuperar.
    """
    try:
        # Passo 1: executa o comando com o workspace como diretório de trabalho.
        result = subprocess.run(
            command,
            shell=True,
            cwd=WORKSPACE,
            capture_output=True,
            text=True,
            timeout=BASH_TIMEOUT,
            check=False,  # saídas não-zero são expostas como texto, não levantadas
        )
    except subprocess.TimeoutExpired:
        # Passo 2a: em timeout, diz ao modelo explicitamente o que aconteceu e
        # qual deve ser seu próximo movimento.
        return (
            f"[bash timeout after {BASH_TIMEOUT}s] Command was killed. "
            f"If this was expected to take longer, consider running it "
            f"in pieces or breaking the work up."
        )

    # Passo 2b: monta a saída que o modelo verá.
    output = _combine_output(result.stdout, result.stderr) or "(no output)"

    # Passo 3: antecede um marcador de falha em saída não-zero, para que o modelo
    # possa ver sucesso/falha de relance sem analisar códigos de saída.
    if result.returncode != 0:
        return f"[bash exit {result.returncode}] {output}"

    return output