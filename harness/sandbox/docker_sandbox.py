"""Sandbox: um wrapper de container Docker que gerencia seu ciclo de vida para o harness.

É dono do container. Expõe um método execute() para executar comandos dentro dele.
A ferramenta bash pede ao sandbox para executar coisas; o sandbox conhece Docker; a
ferramenta bash permanece sem conhecimento de Docker.
"""

import uuid

import docker
from docker.errors import DockerException, NotFound

from harness.config import (
    BASH_TIMEOUT,
    SANDBOX_CONTAINER_PREFIX,
    SANDBOX_IMAGE,
    SANDBOX_STARTUP_TIMEOUT,
    SANDBOX_WORKSPACE_PATH,
)
from harness.tools.filesystem import WORKSPACE


class Sandbox:
    """É dono de um container Docker para a sessão do agente.

    Ciclo de vida:
    - start() — limpa órfãos de sessões anteriores, cria e inicia um
      container novo, monta o workspace com bind mount.
    - execute(command) — executa um comando shell dentro do container, retorna
      a saída combinada mais o código de saída.
    - stop() — para e remove o container.

    Use como gerenciador de contexto quando possível para garantir a finalização:

        with Sandbox() as sb:
            sb.execute("ls")
            ...

    Ou chame start()/stop() explicitamente para casos em que um gerenciador
    de contexto não é o formato certo (por exemplo, o loop principal do agente em agent.py).
    """

    def __init__(self) -> None:
        # Etapa 1: conecta ao daemon do Docker. Isso levanta DockerException
        # se o daemon não estiver acessível (Docker Desktop não está rodando, etc.).
        self._client = docker.from_env()

        # Etapa 2: dá a este container um nome único usando nosso prefixo.
        # O prefixo nos permite identificar e limpar órfãos; o sufixo UUID
        # mantém o nome de cada novo container único.
        self._container_name = f"{SANDBOX_CONTAINER_PREFIX}{uuid.uuid4().hex[:8]}"

        # Etapa 3: o handle do container é definido por start(); None até lá.
        self._container = None

    def start(self) -> None:
        """Limpa quaisquer containers órfãos e depois cria e inicia um novo."""
        # Etapa 1: remove quaisquer containers deixados para trás por sessões anteriores.
        # Filtra pelo prefixo do nome — qualquer coisa que comece com agent-harness-
        # é nosso (ou era nosso) e deve ser removida.
        self._cleanup_orphans()

        # Etapa 2: cria e inicia o container com o workspace montado via bind mount.
        # detach=True executa em segundo plano; sem isso a chamada
        # bloquearia. tty=True mantém o container vivo após a inicialização (caso contrário
        # um container sem processo ativo sai imediatamente).
        self._container = self._client.containers.run(
            image=SANDBOX_IMAGE,
            name=self._container_name,
            command="sleep infinity",  # mantém o container em execução
            detach=True,
            tty=True,
            working_dir=SANDBOX_WORKSPACE_PATH,
            volumes={
                str(WORKSPACE): {
                    "bind": SANDBOX_WORKSPACE_PATH,
                    "mode": "rw",
                },
            },
        )

        # Etapa 3: espera o container chegar ao estado "running". O Docker
        # geralmente é rápido (menos de um segundo), mas no primeiro pull de uma imagem ou em
        # um daemon lento pode demorar mais.
        self._wait_for_running()

    def execute(self, command: str) -> tuple[int, str, str]:
        """Executa um comando shell dentro do container em execução.

        Retorna (exit_code, stdout, stderr). Expira se o comando rodar
        por mais tempo que BASH_TIMEOUT segundos.
        """
        if self._container is None:
            raise RuntimeError("Sandbox.execute() called before start()")

        # Envolve o comando em `timeout N bash -c "..."` para que o próprio
        # utilitário `timeout` do container cuide disso — assim o próprio container
        # mata um processo travado, não o Python.
        wrapped = f"timeout {BASH_TIMEOUT} bash -c {_shell_quote(command)}"

        # exec_run retorna um ExecResult com exit_code e output.
        # Pedimos streams separados de stdout/stderr via demux=True para que a
        # ferramenta bash possa combiná-los como quiser.
        result = self._container.exec_run(
            wrapped,
            demux=True,
            workdir=SANDBOX_WORKSPACE_PATH,
        )

        exit_code = result.exit_code
        stdout_bytes, stderr_bytes = result.output
        stdout = (stdout_bytes or b"").decode("utf-8", errors="replace")  # pyright: ignore[reportAttributeAccessIssue]
        stderr = (stderr_bytes or b"").decode("utf-8", errors="replace")  # pyright: ignore[reportAttributeAccessIssue]

        return exit_code, stdout, stderr  # pyright: ignore[reportReturnType]

    def stop(self) -> None:
        """Para e remove o container."""
        if self._container is None:
            return  # nunca iniciado, nada para limpar

        try:
            self._container.stop(timeout=5)
        except DockerException:
            # Se stop falhar, a remoção forçada abaixo ainda vai pegá-lo.
            pass

        try:
            self._container.remove(force=True)
        except NotFound:
            # Já sumiu de alguma forma. Tudo bem.
            pass

        self._container = None

    def _cleanup_orphans(self) -> None:
        """Remove quaisquer containers restantes de sessões anteriores que falharam."""
        # Encontra todos os containers cujo nome começa com nosso prefixo. `all=True`
        # inclui containers parados (um container que o SO matou mas nunca
        # limpou estará no estado "exited", não em execução).
        orphans = self._client.containers.list(
            all=True,
            filters={"name": SANDBOX_CONTAINER_PREFIX},
        )

        for orphan in orphans:
            try:
                orphan.remove(force=True)
            except DockerException:
                # Um processo concorrente pode estar limpando; ignore.
                pass

    def _wait_for_running(self) -> None:
        """Bloqueia até o estado do container ser 'running', até o timeout."""
        import time

        deadline = time.time() + SANDBOX_STARTUP_TIMEOUT

        while time.time() < deadline:
            self._container.reload()  # pyright: ignore[reportOptionalMemberAccess]  # atualiza o estado a partir do Docker
            if self._container.status == "running":  # pyright: ignore[reportOptionalMemberAccess]
                return
            time.sleep(0.1)

        raise RuntimeError(
            f"Container {self._container_name} did not reach 'running' state "
            f"within {SANDBOX_STARTUP_TIMEOUT}s (current: {self._container.status})"  # pyright: ignore[reportOptionalMemberAccess]
        )

    def __enter__(self) -> "Sandbox":  # noqa: PYI034
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()


def _shell_quote(s: str) -> str:
    """Coloca uma string entre aspas para interpolação segura em um comando shell.

    Usamos aspas simples e escapamos qualquer aspas simples na própria string
    terminando a aspa, adicionando um ' escapado e reabrindo a aspa.
    """
    return "'" + s.replace("'", "'\\''") + "'"
