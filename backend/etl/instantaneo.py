"""Grava em backend/dados/ as tabelas que a API lê, para ela não acessar o Supabase.

Rodar na pasta backend/, com o .env preenchido: python -m etl.instantaneo
Lê o banco uma vez e roda as mesmas consultas da API (os métodos da classe Dados), então
os arquivos correspondem exatamente ao que a API leria do Supabase. Rode de novo sempre
que as tabelas fato_consumo_domiciliar, fato_consumo_pof_historica ou
projecoes_populacao_idade mudarem no banco, e publique a API.
"""

from pathlib import Path

from app.arquivos import EXTENSAO, PASTA_DADOS, gravar_consulta
from app.dados import Dados


class Gravador:
    """Repassa cada consulta ao cliente real e grava o resultado em `pasta`."""

    def __init__(self, cliente, pasta: Path):
        self._cliente = cliente
        self._pasta = pasta
        self.arquivos: list[tuple[Path, int]] = []

    def selecionar(self, tabela: str, colunas: str, filtros: dict[str, str] | None = None) -> list[dict]:
        linhas = self._cliente.selecionar(tabela, colunas, filtros)
        self.arquivos.append((gravar_consulta(self._pasta, tabela, colunas, filtros, linhas), len(linhas)))
        return linhas


def gerar(cliente, pasta: Path = PASTA_DADOS) -> list[tuple[Path, int]]:
    """Apaga os arquivos antigos e grava as quatro consultas da API; devolve (arquivo, linhas)."""
    pasta.mkdir(parents=True, exist_ok=True)
    for antigo in pasta.glob(f"*{EXTENSAO}"):
        antigo.unlink()
    gravador = Gravador(cliente, pasta)
    dados = Dados(gravador)
    dados.domicilios()  # fato_consumo_domiciliar
    dados.domicilios_historicos()  # fato_consumo_pof_historica
    dados.populacao_por_idade()  # projecoes_populacao_idade, 27 UFs, sexo Ambos
    dados.anos_piramide()  # projecoes_populacao_idade, 27 UFs, Homem e Mulher
    return gravador.arquivos


def main() -> None:
    from app.config import DOTENV, carregar_configuracao
    from app.supabase import criar_cliente

    arquivos = gerar(criar_cliente(carregar_configuracao(dotenv=DOTENV)))
    for caminho, linhas in arquivos:
        print(f"{caminho.name}: {linhas} linhas, {caminho.stat().st_size / 1024:.0f} kB")


if __name__ == "__main__":
    main()
