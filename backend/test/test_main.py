from fastapi.testclient import TestClient

from app import supabase
from app.arquivos import ClienteArquivos
from app.config import Configuracao, ErroFonteDados
from app.dados import obter_dados
from app.main import criar_app

ORIGEM = "http://localhost:5173"
CONFIG = Configuracao(cors_origin=ORIGEM, supabase_url=None)
PARAMS = {"recorte": "chefe_60_mais"}


class Quebrado:
    def domicilios(self):
        raise ErroFonteDados("fora do ar")

    def domicilios_historicos(self):
        return []  # sem as POFs anteriores não há tendência: os arranjos ficam congelados

    def populacao_por_idade(self, localidade="Brasil"):
        raise ErroFonteDados("fora do ar")


def _cliente(repositorio=Quebrado):
    app = criar_app(CONFIG)
    app.dependency_overrides[obter_dados] = repositorio
    return TestClient(app)


def test_cors_libera_a_origem_do_front_end():
    r = _cliente().get("/fontes", headers={"Origin": ORIGEM})
    assert r.headers.get("access-control-allow-origin") == ORIGEM


def test_cors_nao_libera_outra_origem():
    r = _cliente().get("/fontes", headers={"Origin": "https://outro-site.exemplo"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_libera_varias_origens():
    config = Configuracao(cors_origin=f"https://proced.exemplo,{ORIGEM}", supabase_url=None)
    cliente = TestClient(criar_app(config))
    for origem in ["https://proced.exemplo", ORIGEM]:
        r = cliente.get("/fontes", headers={"Origin": origem})
        assert r.headers.get("access-control-allow-origin") == origem


def test_cors_libera_previews_pela_regex():
    config = Configuracao(
        cors_origin=ORIGEM, supabase_url=None, cors_origin_regex=r"https://proced-[a-z0-9-]+\.vercel\.app"
    )
    cliente = TestClient(criar_app(config))
    preview = "https://proced-abc123-time.vercel.app"
    assert cliente.get("/fontes", headers={"Origin": preview}).headers.get("access-control-allow-origin") == preview
    r = cliente.get("/fontes", headers={"Origin": "https://proced-abc.vercel.app.golpe.exemplo"})
    assert "access-control-allow-origin" not in r.headers


def test_documentacao_gerada_pelo_codigo():
    caminhos = _cliente().get("/openapi.json").json()["paths"]
    for caminho in ["/projecoes", "/projecoes/serie", "/arranjos", "/estrutura-etaria/piramide",
                    "/estrutura-etaria/consumo-chefe", "/fontes",
                    "/arranjos/composicao", "/estrutura-etaria/piramides", "/simulador", "/exportar"]:
        assert caminho in caminhos


def test_fonte_indisponivel_vira_503():
    r = _cliente().get("/projecoes/serie", params=PARAMS)
    assert r.status_code == 503
    assert r.json() == {"detail": "Fonte de dados indisponível no momento"}


def test_sem_credenciais_vira_503_sem_expor_detalhe(monkeypatch, tmp_path):
    # sem os arquivos locais (backend/dados/), a API depende do Supabase
    monkeypatch.setattr("app.dados.PASTA_DADOS", tmp_path)
    monkeypatch.setattr(supabase, "carregar_configuracao", lambda **_: CONFIG)
    supabase.obter_cliente.cache_clear()
    obter_dados.cache_clear()
    try:
        r = TestClient(criar_app(CONFIG)).get("/projecoes/serie", params=PARAMS)
        assert r.status_code == 503
        assert "SUPABASE" not in r.text
    finally:
        supabase.obter_cliente.cache_clear()
        obter_dados.cache_clear()


def test_com_arquivos_locais_responde_sem_credenciais_do_supabase(monkeypatch, tmp_path):
    from etl.instantaneo import gerar
    from test.test_arquivos import ClienteCompleto

    gerar(ClienteCompleto(), tmp_path)
    monkeypatch.setattr("app.dados.PASTA_DADOS", tmp_path)
    monkeypatch.setattr(supabase, "carregar_configuracao", lambda **_: CONFIG)
    supabase.obter_cliente.cache_clear()
    obter_dados.cache_clear()
    try:
        r = TestClient(criar_app(CONFIG)).get("/localidades")
        assert r.status_code == 200
        assert isinstance(obter_dados()._cliente, ClienteArquivos)
    finally:
        supabase.obter_cliente.cache_clear()
        obter_dados.cache_clear()


def test_aquecer_conta_as_cargas_e_ignora_falha_da_fonte():
    from app.main import aquecer

    chamadas = []

    def ok():
        chamadas.append("ok")

    def falha():
        raise ErroFonteDados("fora do ar")

    assert aquecer([ok, falha, ok]) == 2
    assert chamadas == ["ok", "ok"]
