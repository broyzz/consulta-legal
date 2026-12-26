"""Transforma o HTML do Planalto em artigos e os artigos em trechos."""

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

# Cerca de 450 tokens: cabe no limite de 512 dos modelos locais, já com o contexto.
LIMITE_DE_CARACTERES = 1500

NIVEIS = ["LIVRO", "TÍTULO", "CAPÍTULO", "SEÇÃO", "SUBSEÇÃO"]
NIVEL_SEM_NUMERO = len(NIVEIS)

# O sufixo só vale colado ao número: "Art. 58-A" é outro artigo, "Art. 58 - A duração" não.
INICIO_DE_ARTIGO = re.compile(r"Art[.\s]*(\d[\d.]*)º?(?:-?([A-Z]{1,2})\b)?")
INICIO_DE_TITULO = re.compile(
    rf"({'|'.join(NIVEIS)})\s+([IVXLC]+(?:-[A-Z])?|ÚNICO)\b", re.IGNORECASE
)
FIM_DA_LEI = re.compile(r"(Este texto não substitui|Brasília, \d|Rio de Janeiro, \d|1º GRUPO)")
NOTA_DE_ALTERACAO = re.compile(
    r"\s*\((?:Reda[çc][ãa]o dada|Inclu[ií]d[oa]|Vide|Vig[êe]ncia|Regulamento|Renumerad[oa]"
    r"|Produ[çc][ãa]o de efeitos?|Express[ãa]o)[^()]*\)",
    re.IGNORECASE,
)


@dataclass
class Artigo:
    lei: str
    numero: str
    contexto: str
    texto: str
    link: str


@dataclass(frozen=True)
class Trecho:
    id: str
    lei: str
    artigo: str
    parte: int
    contexto: str
    texto: str
    link: str

    @property
    def texto_para_busca(self) -> str:
        """Texto com a localização na lei e sem as notas de alteração, que só geram ruído."""
        corpo = NOTA_DE_ALTERACAO.sub("", self.texto)
        return f"{self.lei}, artigo {self.artigo}. {self.contexto}\n{corpo}"


def limpar(texto: str) -> str:
    """Junta espaços e padroniza o ordinal, que o site escreve como "1o", "1°" ou "1º"."""
    texto = re.sub(r"\s+", " ", texto).strip().replace("°", "º")
    texto = re.sub(r"\.{4,}", "...", texto)  # linhas pontilhadas de tabelas
    texto = re.sub(r"(?<=\d) ?º", "º", texto)
    return re.sub(r"(?<=\d)o(?=[\s.,;:)-]|$)", "º", texto)


def dividir_em_artigos(html: str, lei: str, fonte: str) -> list[Artigo]:
    # O html5lib fecha os <p> abertos como um navegador; outros leitores duplicam texto.
    pagina = BeautifulSoup(html, "html5lib")
    ancoras = _ancoras(pagina)  # antes da remoção: há âncoras dentro do texto riscado
    _remover_texto_revogado(pagina)

    artigos: list[Artigo] = []
    titulos = _Titulos()
    em_artigo = False
    for paragrafo in pagina.find_all("p"):
        texto = limpar(paragrafo.get_text())
        if not texto:
            continue
        if artigos and FIM_DA_LEI.match(texto):
            break
        if INICIO_DE_TITULO.match(texto) or (titulos and _centralizado(paragrafo)):
            titulos.adicionar(texto, continua=not em_artigo)
            em_artigo = False
        elif titulos and (inicio := INICIO_DE_ARTIGO.match(texto)):
            # Exigir um título antes descarta os artigos do decreto que aprova a CLT.
            numero = _numero(inicio)
            ancora = f"art{numero.lower().replace('-', '')}"
            link = f"{fonte}#{ancoras[ancora]}" if ancora in ancoras else fonte
            artigos.append(Artigo(lei, numero, titulos.caminho(), texto, link))
            em_artigo = True
        elif em_artigo:
            artigos[-1].texto += f"\n{texto}"
    return artigos


def dividir_em_trechos(artigo: Artigo, limite: int = LIMITE_DE_CARACTERES) -> list[Trecho]:
    """Mantém o artigo inteiro ou, se for longo, agrupa os parágrafos até o limite."""
    grupos: list[str] = []
    for paragrafo in artigo.texto.split("\n"):
        if grupos and len(grupos[-1]) + len(paragrafo) < limite:
            grupos[-1] += f"\n{paragrafo}"
        else:
            grupos.append(paragrafo)

    base = f"{artigo.lei}-art-{artigo.numero}".lower()
    return [
        Trecho(
            id=base if parte == 1 else f"{base}-parte-{parte}",
            lei=artigo.lei,
            artigo=artigo.numero,
            parte=parte,
            contexto=artigo.contexto,
            texto=texto,
            link=artigo.link,
        )
        for parte, texto in enumerate(grupos, start=1)
    ]


@dataclass
class _Titulos:
    """Caminho atual na lei, como "TÍTULO I ... > CAPÍTULO II ..."."""

    pilha: list[tuple[int, str]] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.pilha)

    def adicionar(self, texto: str, continua: bool) -> None:
        texto = NOTA_DE_ALTERACAO.sub("", texto).strip()
        if not re.search(r"\w", texto):
            return
        numerado = INICIO_DE_TITULO.match(texto)
        if not numerado and continua:
            nivel, anterior = self.pilha.pop()
            self.pilha.append((nivel, f"{anterior} {texto}"))
            return
        nivel = NIVEIS.index(numerado[1].upper()) if numerado else NIVEL_SEM_NUMERO
        self.pilha = [item for item in self.pilha if item[0] < nivel]
        self.pilha.append((nivel, texto))

    def caminho(self) -> str:
        return " > ".join(texto for _, texto in self.pilha)


def _ancoras(pagina: BeautifulSoup) -> dict[str, str]:
    """Relaciona "art59" ao nome usado na página, que pode ser "art59", "Art59." ou "art59.1".

    Quando há várias, fica a última: as redações antigas aparecem antes da atual.
    """
    nomes = [str(a["name"]).strip() for a in pagina.select("a[name]")]
    return {re.sub(r"\.+\d*$", "", nome).lower(): nome for nome in nomes}


def _numero(inicio: re.Match[str]) -> str:
    numero = inicio[1].replace(".", "")
    return f"{numero}-{inicio[2]}" if inicio[2] else numero


def _remover_texto_revogado(pagina: BeautifulSoup) -> None:
    for riscado in pagina.select("strike, s, del, [style*=line-through]"):
        # Riscos de um ou dois caracteres são erros de formatação, como em "§ 1<s>º</s>".
        if len(riscado.get_text().strip()) > 2:
            riscado.decompose()


def _centralizado(paragrafo: Tag) -> bool:
    if paragrafo.find_parent("table"):
        return False  # célula de tabela, como a de alíquotas do art. 580 da CLT
    alinhamento = str(paragrafo.get("align", "")).lower()
    estilo = str(paragrafo.get("style", "")).replace(" ", "").lower()
    return (
        alinhamento == "center"
        or "text-align:center" in estilo
        or paragrafo.find_parent("center") is not None
    )
