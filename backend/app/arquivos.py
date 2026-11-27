"""Leitura das tabelas a partir de arquivos locais, sem acessar o Supabase.

Motivo: no plano gratuito, o Supabase limita o tráfego de saída a 5,5 GB por mês. No
Vercel, cada instância nova da API relia as tabelas inteiras do banco (centenas de
milhares de linhas), e o tráfego chegou a 11,22 GB em novembro de 2026. As tabelas
usadas pela API são estáticas, então ficam gravadas em backend/dados/, publicadas
junto com a função, e são geradas a partir do banco por `python -m etl.instantaneo`.

O cliente tem a mesma interface do ClienteSupabase (`selecionar` e `gravar`): a classe
Dados não muda. Cada arquivo guarda o resultado de uma consulta exata (tabela, colunas e
filtros), na ordem em que o Supabase devolveu as linhas.
"""

import gzip
import hashlib
import json
from pathlib import Path

from app.config import ErroFonteDados

PASTA_DADOS = Path(__file__).resolve().parents[1] / "dados"
EXTENSAO = ".json.gz"
TABELA_CENARIOS = "cenario_salvo"  # RF09: sem banco, os cenários ficam na memória da instância


def nome_do_arquivo(tabela: str, colunas: str, filtros: dict[str, str] | None = None) -> str:
    """Nome do arquivo de uma consulta; a ordem dos filtros não importa."""
    chave = json.dumps([tabela, colunas, sorted((filtros or {}).items())], ensure_ascii=False)
    return f"{tabela}-{hashlib.sha256(chave.encode('utf-8')).hexdigest()[:12]}{EXTENSAO}"


def gravar_consulta(pasta: Path, tabela: str, colunas: str, filtros: dict[str, str] | None, linhas: list[dict]) -> Path:
    """Grava o resultado de uma consulta: cabeçalho das colunas e uma lista por linha.

    O gzip sai sem data de gravação, para o mesmo conteúdo gerar sempre o mesmo arquivo (RNF08).
    """
    nomes = colunas.split(",")
    corpo = []
    for numero, linha in enumerate(linhas):
        if set(linha) != set(nomes):
            raise ValueError(f"{tabela}: a linha {numero} tem as colunas {sorted(linha)}, esperadas {sorted(nomes)}")
        corpo.append([linha[nome] for nome in nomes])
    conteudo = {"tabela": tabela, "colunas": nomes, "filtros": dict(sorted((filtros or {}).items())), "linhas": corpo}
    texto = json.dumps(conteudo, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / nome_do_arquivo(tabela, colunas, filtros)
    with open(caminho, "wb") as arquivo, gzip.GzipFile(fileobj=arquivo, mode="wb", mtime=0, filename="") as comprimido:
        comprimido.write(texto)
    return caminho


def tem_arquivos(pasta: Path = PASTA_DADOS) -> bool:
    return pasta.is_dir() and any(pasta.glob(f"*{EXTENSAO}"))


class ClienteArquivos:
    """Lê as consultas gravadas em `pasta`. Só os cenários do Simulador aceitam gravação,
    e nem eles vão para disco: a classe Dados já os guarda em memória."""

    def __init__(self, pasta: Path = PASTA_DADOS):
        self._pasta = pasta

    def selecionar(self, tabela: str, colunas: str, filtros: dict[str, str] | None = None) -> list[dict]:
        if tabela == TABELA_CENARIOS:
            return []  # nenhum cenário salvo fora da memória: o Simulador calcula e guarda
        caminho = self._pasta / nome_do_arquivo(tabela, colunas, filtros)
        if not caminho.is_file():
            raise ErroFonteDados(f"{tabela}: consulta sem arquivo local ({caminho.name}); rode python -m etl.instantaneo")
        try:
            with gzip.open(caminho, "rt", encoding="utf-8") as arquivo:
                conteudo = json.load(arquivo)
        except (OSError, ValueError) as erro:
            raise ErroFonteDados(f"{tabela}: arquivo local ilegível ({caminho.name})") from erro
        nomes = conteudo["colunas"]
        return [dict(zip(nomes, linha)) for linha in conteudo["linhas"]]

    def gravar(self, tabela: str, linhas: list[dict], conflito: str) -> None:
        if tabela != TABELA_CENARIOS:
            raise ErroFonteDados(f"{tabela}: as tabelas de dados são só de leitura")
