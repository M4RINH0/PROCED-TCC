"""Leitura das tabelas a partir de arquivos locais (app/arquivos.py) e o gerador (etl/instantaneo.py)."""

import gzip
import json

import pytest

from app.arquivos import PASTA_DADOS, ClienteArquivos, gravar_consulta, nome_do_arquivo, tem_arquivos
from app.config import ErroFonteDados
from app.dados import Dados, escolher_cliente
from etl.instantaneo import gerar

LINHAS = [{"a": 1, "b": "x"}, {"a": 2.5, "b": None}]


class ClienteCompleto:
    """Banco falso que responde às quatro consultas da API com exatamente as colunas pedidas."""

    def __init__(self):
        self.chamadas = []

    def selecionar(self, tabela, colunas, filtros=None):
        self.chamadas.append(tabela)
        nomes = colunas.split(",")
        if tabela == "fato_consumo_domiciliar":
            valores = [
                {"id_domicilio": 1, "sigla_uf": "DF", "arranjo_familiar": "Casal ou Dupla", "idade_chefe": 70, "qtd_moradores": 2,
                 "consumo_total_kwh": 185.0, "consumo_per_capita_kwh": 92.5, "gasto_total_rs": None, "peso_final": 500.0},
                {"id_domicilio": 2, "sigla_uf": "GO", "arranjo_familiar": "Unipessoal (Mononuclear)", "idade_chefe": 45, "qtd_moradores": 1,
                 "consumo_total_kwh": 120.0, "consumo_per_capita_kwh": 120.0, "gasto_total_rs": 98.4, "peso_final": 812.3},
            ]
        elif tabela == "fato_consumo_pof_historica":
            valores = [{"ano_pof": 2008, "arranjo_familiar": "Casal ou Dupla", "idade_chefe": 66, "peso_final": 300.0, "energia_rede_geral": True}]
        elif "sexo" in nomes:
            valores = [
                {"localidade": "DF", "ano": 2026, "sexo": "Homem", "idade": 60, "populacao": 7},
                {"localidade": "DF", "ano": 2026, "sexo": "Mulher", "idade": 60, "populacao": 9},
            ]
        else:
            valores = [
                {"localidade": "DF", "ano": 2018, "idade": 60, "populacao": 10},
                {"localidade": "GO", "ano": 2030, "idade": 61, "populacao": 20},
            ]
        return [{n: v[n] for n in nomes} for v in valores]


# ---------- nome do arquivo ----------

def test_nome_do_arquivo_nao_depende_da_ordem_dos_filtros():
    assert nome_do_arquivo("t", "a,b", {"x": "1", "y": "2"}) == nome_do_arquivo("t", "a,b", {"y": "2", "x": "1"})


def test_nome_do_arquivo_muda_com_tabela_colunas_ou_filtros():
    base = nome_do_arquivo("t", "a,b", {"x": "1"})
    assert len({base, nome_do_arquivo("u", "a,b", {"x": "1"}), nome_do_arquivo("t", "a", {"x": "1"}), nome_do_arquivo("t", "a,b", {"x": "2"})}) == 4
    assert base.startswith("t-") and base.endswith(".json.gz")


def test_sem_filtros_e_com_filtros_vazios_e_a_mesma_consulta():
    assert nome_do_arquivo("t", "a") == nome_do_arquivo("t", "a", {})


# ---------- gravar e ler ----------

def test_grava_e_le_a_mesma_consulta_na_mesma_ordem(tmp_path):
    gravar_consulta(tmp_path, "t", "a,b", {"x": "1"}, LINHAS)
    assert ClienteArquivos(tmp_path).selecionar("t", "a,b", {"x": "1"}) == LINHAS


def test_tabela_vazia_e_lida_como_lista_vazia(tmp_path):
    gravar_consulta(tmp_path, "t", "a", None, [])
    assert ClienteArquivos(tmp_path).selecionar("t", "a") == []


def test_linha_com_colunas_diferentes_das_pedidas_e_recusada(tmp_path):
    with pytest.raises(ValueError, match="colunas"):
        gravar_consulta(tmp_path, "t", "a,b", None, [{"a": 1}])


def test_o_mesmo_conteudo_gera_o_mesmo_arquivo(tmp_path):
    caminho = gravar_consulta(tmp_path, "t", "a,b", None, LINHAS)
    primeiro = caminho.read_bytes()
    gravar_consulta(tmp_path, "t", "a,b", None, LINHAS)
    assert caminho.read_bytes() == primeiro  # sem data no gzip (RNF08)


def test_arquivo_guarda_a_origem_da_consulta(tmp_path):
    caminho = gravar_consulta(tmp_path, "t", "a,b", {"x": "1"}, LINHAS)
    with gzip.open(caminho, "rt", encoding="utf-8") as arquivo:
        conteudo = json.load(arquivo)
    assert conteudo["tabela"] == "t" and conteudo["colunas"] == ["a", "b"] and conteudo["filtros"] == {"x": "1"}


def test_consulta_sem_arquivo_e_erro_da_fonte(tmp_path):
    with pytest.raises(ErroFonteDados, match="etl.instantaneo"):
        ClienteArquivos(tmp_path).selecionar("t", "a")


def test_arquivo_corrompido_e_erro_da_fonte(tmp_path):
    (tmp_path / nome_do_arquivo("t", "a")).write_bytes(b"isto nao e gzip")
    with pytest.raises(ErroFonteDados, match="ilegível"):
        ClienteArquivos(tmp_path).selecionar("t", "a")


# ---------- cenários do Simulador (RF09) ----------

def test_cenario_salvo_nao_existe_fora_da_memoria(tmp_path):
    assert ClienteArquivos(tmp_path).selecionar("cenario_salvo", "resultado", {"versao_modelo": "eq.1"}) == []


def test_gravar_cenario_nao_falha_e_dados_guarda_em_memoria(tmp_path):
    dados = Dados(ClienteArquivos(tmp_path))
    dados.salvar_cenario({"ano": 2050}, "v1", {"valor": 1})
    assert dados.obter_cenario({"ano": 2050}, "v1") == {"valor": 1}
    assert dados.obter_cenario({"ano": 2060}, "v1") is None


def test_tabelas_de_dados_sao_so_de_leitura(tmp_path):
    with pytest.raises(ErroFonteDados, match="só de leitura"):
        ClienteArquivos(tmp_path).gravar("fato_consumo_domiciliar", [{}], "id")


# ---------- escolha da fonte ----------

def test_tem_arquivos(tmp_path):
    assert not tem_arquivos(tmp_path / "nao_existe")
    assert not tem_arquivos(tmp_path)
    gravar_consulta(tmp_path, "t", "a", None, [])
    assert tem_arquivos(tmp_path)


def test_escolhe_arquivos_quando_existem(tmp_path):
    gravar_consulta(tmp_path, "t", "a", None, [])
    assert isinstance(escolher_cliente(tmp_path), ClienteArquivos)


def test_sem_arquivos_usa_o_supabase(tmp_path, monkeypatch):
    sentinela = object()
    monkeypatch.setattr("app.dados.obter_cliente", lambda: sentinela)
    assert escolher_cliente(tmp_path) is sentinela


# ---------- gerador (etl/instantaneo.py) ----------

def test_gerador_grava_as_quatro_consultas_da_api(tmp_path):
    arquivos = gerar(ClienteCompleto(), tmp_path)
    assert len(arquivos) == 4
    assert sorted(p.name.split("-")[0] for p, _ in arquivos) == [
        "fato_consumo_domiciliar", "fato_consumo_pof_historica", "projecoes_populacao_idade", "projecoes_populacao_idade",
    ]
    assert [n for _, n in arquivos] == [2, 1, 2, 2]


def test_gerador_apaga_arquivos_antigos(tmp_path):
    antigo = gravar_consulta(tmp_path, "tabela_antiga", "a", None, [])
    gerar(ClienteCompleto(), tmp_path)
    assert not antigo.exists()


def test_dados_dos_arquivos_iguais_aos_do_banco(tmp_path):
    """Equivalência: a classe Dados devolve o mesmo lendo do banco ou dos arquivos gerados."""
    gerar(ClienteCompleto(), tmp_path)
    do_banco = Dados(ClienteCompleto())
    dos_arquivos = Dados(ClienteArquivos(tmp_path))
    assert dos_arquivos.domicilios() == do_banco.domicilios()
    assert dos_arquivos.domicilios_historicos() == do_banco.domicilios_historicos()
    assert dos_arquivos.populacao_por_idade("DF") == do_banco.populacao_por_idade("DF")
    assert dos_arquivos.populacao_por_idade() == do_banco.populacao_por_idade()
    assert dos_arquivos.anos_piramide() == do_banco.anos_piramide()
    assert dos_arquivos.populacao_por_sexo(2026, "DF") == do_banco.populacao_por_sexo(2026, "DF")


# ---------- arquivos publicados com a API ----------

@pytest.mark.skipif(not tem_arquivos(PASTA_DADOS), reason="backend/dados/ ainda não foi gerada")
def test_arquivos_publicados_cobrem_todas_as_consultas_da_api():
    dados = Dados(ClienteArquivos(PASTA_DADOS))
    assert len(dados.domicilios()) > 50_000
    assert len(dados.domicilios_historicos()) > 80_000
    assert set(dados.populacao_por_idade()) >= {2018, 2026, 2070}
    assert dados.anos_piramide()[0] == 2026 and dados.anos_piramide()[-1] == 2070
    assert all(d.peso > 0 for d in dados.domicilios())  # toda média usa peso_final
