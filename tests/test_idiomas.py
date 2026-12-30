# -*- coding: utf-8 -*-
# Ingles como base, com portugues e espanhol completos.
import ast
import html.parser
import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simulador as sim  # noqa: E402

sys.path.insert(0, sim.RAIZ)
import gettext  # noqa: E402

import idiomas  # noqa: E402

# Roda num processo com o idioma pedido e imprime frases prontas, uma por linha.
FRASES = r'''
import sys, time, tempfile, os
sys.path.insert(0, %r)
import simulador as sim
from decimal import Decimal as D
from marketToolsLib import alertas as ale, dados, linhas, moedas, numeros as num, rede, servico as srv, textos, fontes
net = sim.Internet(); rede.baixar_json = net; rede.Ritmo.esperar = lambda s: None
hora = [time.time()]; net.agora = lambda: hora[0]
d = dados.Dados(os.path.join(tempfile.mkdtemp(), "d.json")); d.moeda = "USD"
avisos = []
s = srv.Servico(d, lambda f, *a: f(*a), avisos.append, lambda: hora[0], sim.FilaImediata)
btc = {"tipo": "cripto", "id": "bitcoin", "sigla": "BTC", "nome": "Bitcoin"}
d.favoritos.append(dict(btc))
s.tique()
def p(x): sys.stdout.buffer.write((str(x).replace("\n", " ") + "\n").encode("utf-8"))
p(linhas.fala_dos_favoritos(s))
for v in ("1", "1.5", "2", "0.5"): p(num.preco(D(v), "EUR"))
p(num.preco(D(1), "CAD")); p(num.grande(D("1200000000000"), "EUR")); p(num.grande(D("2500000000"), "EUR"))
p(num.data("2025-12-16")); p(num.data("2025-12-16", True)); p(num.numero(D("1234567.5"), 1))
p(s.alertas.criar(s.alertas.modelo(btc), ale.SOBE, D(40000), False))
s.alertas.criar(s.alertas.modelo(btc), ale.SOBE, D(46000), False)
p(linhas.fala_dos_alertas(s))
net.kraken["XBTUSD"] = ("XXBTZUSD", "46010") + net.kraken["XBTUSD"][2:]
hora[0] += 31; s.tique_alertas(); p(avisos[-1])
s.aba = "moedas"
for _i in range(6): s.tique()  # um boletim do Banco Central por vez
for c, r, v in linhas.LinhaMoeda(s, "EUR").campos(): p(r + ": " + v)
for c, r, v in linhas.linha_de(s, btc).campos(): p(r + ": " + v)
p(srv.mensagem_de_erro(fontes.BancoCentral.nome, rede.ErroFonte("tempo")))
p(textos.explicar(btc, "volume")); p(textos.CREDITOS)
for m in fontes.FIAT: p(textos.explicar({"tipo": "moeda", "id": m, "sigla": m, "nome": moedas.NOMES[m]}, "ptax"))
''' % os.path.dirname(os.path.abspath(__file__))

# Abre a janela e as caixas de dialogo e imprime tudo o que aparece nelas.
JANELAS = r'''
import sys
sys.path.insert(0, %r)
import test_janelas as T, simulador as sim, wx
class X(T.Janelas):
	def runTest(self):
		j = self.abrir()
		from marketToolsLib import telas
		a = j.s.alertas
		self.tecla(wx.WXK_TAB, ctrl=True); self.esperar(0.5)
		modelo = a.modelo(j.l_criptos.linhas[0].item)
		d1 = telas.AlertaDialog(j, a, modelo, None)
		d2 = telas.ConfirmarDialog(j, "Market Tools", "")
		p = self.dialogo.categoryClasses[0](self.quadro)
		def ver(w):
			if isinstance(w, wx.Choice): textos.extend(w.GetStrings())
			elif isinstance(w, wx.Notebook): textos.extend(w.GetPageText(i) for i in range(w.GetPageCount()))
			elif isinstance(w, (wx.StaticText, wx.Button, wx.CheckBox, wx.Dialog)): textos.append(w.GetLabel())
			for f in w.GetChildren(): ver(f)
		textos = [r for l in j.l_criptos.linhas for _a, r in j.acoes_de(l)]
		for w in (j, d1, d2, p): ver(w)
		for l in j.listas.values(): textos.extend(l.GetItemText(i) for i in range(l.GetItemCount()))
		sys.stdout.buffer.write(("\n".join(textos)).encode("utf-8"))
		d1.Destroy(); d2.Destroy(); p.Destroy()
import unittest
r = unittest.TextTestRunner(stream=sys.stderr).run(unittest.TestSuite([X()]))
sys.exit(not r.wasSuccessful())
''' % os.path.dirname(os.path.abspath(__file__))


def rodar(codigo, idioma):
	r = subprocess.run([sys.executable, "-c", codigo], env=dict(os.environ, MT_IDIOMA=idioma), capture_output=True, timeout=90)
	if r.returncode:
		raise AssertionError(r.stderr.decode("utf-8", "replace")[-3000:])
	return r.stdout.decode("utf-8").splitlines()


class Catalogos(unittest.TestCase):
	def setUp(self):
		self.textos = list(idiomas.textos())

	def test_nenhum_texto_sem_traducao(self):
		for idioma in idiomas.IDIOMAS:
			po = idiomas.ler_po(idiomas.caminho_po(idioma))
			self.assertEqual([t for t in self.textos if not po.get(t)], [], idioma)
			self.assertEqual([t for t in po if t not in self.textos], [], idioma)
			mo = gettext.translation("nvda", os.path.join(sim.RAIZ, "locale"), [idioma])
			self.assertEqual([t for t in po if mo.gettext(t) != po[t]], [], idioma + ": rode py idiomas.py")

	def test_variaveis_e_letras_de_atalho(self):
		for idioma in idiomas.IDIOMAS:
			for t, v in idiomas.ler_po(idiomas.caminho_po(idioma)).items():
				for forma in v.split("|"):
					self.assertEqual(sorted(re.findall(r"{\w+}", t)), sorted(re.findall(r"{\w+}", forma)), t)
				self.assertEqual(t.count("&"), v.count("&"), t)

	def test_a_base_esta_em_ingles(self):
		for t in self.textos:
			self.assertNotRegex(t, "[ãõçáéêóúñ]", t)

	def test_texto_solto_fora_da_traducao(self):
		"""Um texto com acento fora de _() seria falado em portugues para todos."""
		for caminho in idiomas.arquivos():
			with open(caminho, encoding="utf-8") as f:
				arvore = ast.parse(f.read())
			dentro = {id(a) for n in ast.walk(arvore) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_" for a in n.args}
			docs = {id(n.value) for n in ast.walk(arvore) if isinstance(n, ast.Expr)}
			for n in ast.walk(arvore):
				if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in dentro | docs:
					if n.value not in ("intermediário", "\u00a0"):  # o que o Banco Central devolve; espaco fixo
						self.assertTrue(n.value.isascii(), (caminho, n.lineno, n.value))

	def test_letras_de_atalho_sem_repeticao_no_menu_e_nas_abas(self):
		grupos = [["Add to &favorites", "Create &alert", "View &history", "Co&mpare with...", "Calculate &7 days", "&Copy this information",
			"Copy all &information", "&What is this?"],
			["Remove from &favorites", "Create &alert", "View &history", "Co&mpare with...", "Calculate &7 days", "&Copy this information",
			"Copy all &information", "&What is this?"],
			["&Pause", "&Edit", "&Delete", "&Copy this information", "Copy all &information"],
			["&Resume", "&Edit", "&Delete", "&Copy this information", "Copy all &information"],
			["&Search by name or symbol:", "Search &all coins", "S&how:", "Mi&nimum price:", "Ma&ximum price:",
			"Clear search and &filters", "&Close"],
			["Amount to con&vert:", "&From:", "&To:", "Co&nvert", "&Close"], ["&Pause all", "C&lear history", "&Close"],
			["&Resume all", "C&lear history", "&Close"],
			["&Notify me when the price:", "Alert &type:", "&Value, in {moeda}:", "Notify me &again if it happens again", "&Save"],
			["&Notify me when the price:", "Alert &type:", "&Value, in {moeda}:", "Notify me &again if it happens again", "&Create"],
			["&Notify me when the price:", "Alert &type:", "&Percentage from the current price:", "Notify me &again if it happens again",
			"&Create"], ["&Search by name or symbol:", "C&oins:", "&Compare"], ["&Period:", "&Export as CSV...", "&Close"], ["Copy &all", "&Close"],
			["&Default currency for prices:", "&Update Kraken prices and check alerts every how many seconds:",
			"&Speak when the focused coin changes", "Minimum &change to speak:", "&Play a short sound when an alert goes off",
			"&Information in the lists...", "CoinGecko free &key, optional (paste it with Control+V instead of typing):"]]
		for idioma in ("en",) + idiomas.IDIOMAS:
			po = idiomas.ler_po(idiomas.caminho_po(idioma)) if idioma != "en" else {}
			for g in grupos:
				self.assertEqual([t for t in g if t not in self.textos], [])
				letras = [re.search("&(.)", po.get(t, t)).group(1).lower() for t in g]
				self.assertEqual(len(set(letras)), len(letras), (idioma, [po.get(t, t) for t in g]))

	def test_manuais_e_descricoes(self):
		class Contar(html.parser.HTMLParser):
			def __init__(self):
				super().__init__()
				self.tags = []

			def handle_starttag(self, tag, attrs):
				self.tags.append(tag)
		estruturas = {}
		with open(os.path.join(sim.RAIZ, "manifest.ini"), encoding="utf-8") as f:
			manifesto = f.read()
		versao = re.search('^version = "(.+)"', manifesto, re.M).group(1)
		for idioma in ("en", "pt_BR", "es"):
			with open(os.path.join(sim.RAIZ, "doc", idioma, "readme.html"), encoding="utf-8") as f:
				texto = f.read()
			self.assertEqual(texto.count(versao), 2, idioma)
			c = Contar()
			c.feed(texto)
			estruturas[idioma] = c.tags
			if idioma != "en":
				with open(os.path.join(sim.RAIZ, "locale", idioma, "manifest.ini"), encoding="utf-8") as f:
					self.assertRegex(f.read(), '(?m)^description = ".{80,}"$')
		self.assertEqual(estruturas["en"], estruturas["pt_BR"])
		self.assertEqual(estruturas["en"], estruturas["es"])

	def test_manual_cita_todas_as_abas_e_as_acoes_principais(self):
		with open(os.path.join(sim.RAIZ, "marketToolsLib", "telas.py"), encoding="utf-8") as f:
			abas = re.findall(r'self\._pagina\(_\("(.+?)"\)\)', f.read())
		self.assertEqual(len(abas), 5)
		acoes = ["Create &alert", "View &history", "Co&mpare with...", "What if I had &bought?", "Simulate &monthly purchases",
			"&Sell...", "&Compare with a single purchase", "&Export as CSV...", "&Buy...", "&Start over..."]
		self.assertEqual([t for t in acoes if t not in self.textos], [])
		for idioma in ("en",) + idiomas.IDIOMAS:
			po = idiomas.ler_po(idiomas.caminho_po(idioma)) if idioma != "en" else {}
			with open(os.path.join(sim.RAIZ, "doc", idioma, "readme.html"), encoding="utf-8") as f:
				manual = f.read()
			linha = next(l for l in manual.splitlines() if l.startswith("<li>Control+Tab"))
			self.assertEqual([a for a in abas if po.get(a, a) not in linha], [], idioma)
			nomes = [po.get(t, t).replace("&", "").replace("...", "") for t in acoes]
			self.assertEqual([n for n in nomes if '"%s"' % n not in manual], [], idioma)

	def test_termos_no_manual_e_no_leia_me(self):
		"""Cada linha de "Fontes e avisos", dos termos em diante, esta no manual do mesmo idioma."""
		ingles = [t for t in self.textos]
		comeco, fim = ingles.index("Terms of use and disclaimer"), ingles.index("Privacy")
		with open(os.path.join(sim.RAIZ, "manifest.ini"), encoding="utf-8") as f:
			manifesto = f.read()
		versao, url = (re.search('^%s = "(.+)"' % c, manifesto, re.M).group(1) for c in ("version", "url"))
		for idioma, leia_me in (("en", "README.md"), ("pt_BR", "README.pt-BR.md"), ("es", "README.es.md")):
			po = idiomas.ler_po(idiomas.caminho_po(idioma)) if idioma != "en" else {}
			with open(os.path.join(sim.RAIZ, "doc", idioma, "readme.html"), encoding="utf-8") as f:
				manual = f.read()
			sem_tags = re.sub("<[^>]+>", "", manual)
			for t in ingles[comeco:fim + 1]:
				self.assertIn(po.get(t, t), sem_tags, idioma)
			self.assertIn(url + "/issues", manual)
			with open(os.path.join(sim.RAIZ, leia_me), encoding="utf-8") as f:
				texto = f.read()
			self.assertIn(versao, texto)
			self.assertIn(url + "/releases", texto)


class Frases(unittest.TestCase):
	def test_ingles(self):
		f = rodar(FRASES, "en")
		self.assertEqual(f[0], "Bitcoin, 43,560 dollars, down 3.4%.")
		self.assertEqual(f[1:5], ["1.00 euro", "1.50 euros", "2.00 euros", "0.50 euros"])
		self.assertEqual(f[5:11], ["1.00 Canadian dollar", "1.2 trillion euros", "2.5 billion euros", "December 16, 2025",
			"Tuesday, December 16, 2025", "1,234,567.5"])
		self.assertTrue(f[11].startswith("The price is already 43,560 dollars, at or above that target."), f[11])
		self.assertEqual(f[12], "Bitcoin, rises to 46,000 dollars, active.")
		self.assertEqual(f[13], "Alert: Bitcoin reached 46,010 dollars. Your target was 46,000 dollars.")
		self.assertIn("closing bulletin", f[16])
		self.assertIn("Central Bank of Brazil took too long to answer.", f)

	def test_espanhol(self):
		f = rodar(FRASES, "es")
		self.assertEqual(f[0], "Bitcoin, 43.560 dólares, bajó 3,4%.")
		self.assertEqual(f[1:5], ["1,00 euro", "1,50 euros", "2,00 euros", "0,50 euros"])
		self.assertEqual(f[5:11], ["1,00 dólar canadiense", "1,2 billones de euros", "2,5 mil millones de euros",
			"16 de diciembre de 2025", "martes, 16 de diciembre de 2025", "1.234.567,5"])
		self.assertEqual(f[12], "Bitcoin, subir a 46.000 dólares, activa.")
		self.assertEqual(f[13], "Alerta: Bitcoin llegó a 46.010 dólares. Tu objetivo era 46.000 dólares.")

	def test_portugues(self):
		f = rodar(FRASES, "pt_BR")
		self.assertEqual(f[1:7], ["1,00 euro", "1,50 euro", "2,00 euros", "0,50 euro", "1,00 dólar canadense", "1,2 trilhão de euros"])
		self.assertEqual(f[13], "Alerta: Bitcoin chegou a 46.010 dólares. Seu alvo era 46.000 dólares.")

	def test_outro_idioma_ouve_ingles(self):
		f = rodar(FRASES, "fr")
		self.assertEqual(f[0], "Bitcoin, 43\u00a0560 dollars, down 3,4%.")  # texto em ingles, numero do idioma do NVDA
		self.assertEqual(f[2], "1,50 euros")

	def _sem_restos(self, linhas_, idioma):
		"""Nenhuma frase de outro idioma no meio."""
		po = {i: idiomas.ler_po(idiomas.caminho_po(i)) for i in idiomas.IDIOMAS}
		certos = set(po[idioma].values()) if idioma in po else set(idiomas.textos())
		outros = {t for i in po if i != idioma for t in po[i].values()} | (set(idiomas.textos()) if idioma != "en" else set())
		# So textos com mais de uma palavra: "volume" e "euro" existem em varios idiomas.
		outros = {t.replace("&", "") for t in outros - certos if " " in t and "{" not in t and len(t) > 9}
		for l in linhas_:
			for t in outros:
				self.assertNotIn(t, l.replace("&", ""), idioma)

	def test_frases_sem_mistura(self):
		for idioma in ("en", "es", "pt_BR"):
			self._sem_restos(rodar(FRASES, idioma), idioma)

	def test_janelas_sem_mistura(self):
		try:
			import wx  # noqa: F401
		except (ImportError, AttributeError):  # wx ausente ou de outra versao do Python
			self.skipTest("sem wxPython")
		for idioma, aba in (("en", "Tracking"), ("es", "Seguimiento"), ("pt_BR", "Acompanhamento")):
			textos = rodar(JANELAS, idioma)
			self.assertIn(aba, textos)
			self.assertGreater(len(textos), 60)
			self._sem_restos(textos, idioma)


if __name__ == "__main__":
	unittest.main()
