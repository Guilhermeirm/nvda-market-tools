# -*- coding: utf-8 -*-
# NVDA e internet de mentira, para testar fora do NVDA. As respostas seguem o formato
# real das fontes; os valores sao inventados. Nada daqui vai para o pacote.
import builtins
import gettext
import json
import os
import re
import sys
import time
import types
import urllib.parse
from decimal import Decimal

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (RAIZ, os.path.join(RAIZ, "globalPlugins")):
	if p not in sys.path:
		sys.path.insert(0, p)

falas, copiados = [], []
# O idioma do NVDA de mentira. Os textos sao traduzidos ao importar os modulos, como no NVDA:
# para testar outro, abre-se outro processo com MT_IDIOMA (ver test_idiomas.py).
IDIOMA_INICIAL = os.environ.get("MT_IDIOMA", "pt_BR")
IDIOMA = [IDIOMA_INICIAL]


def _modulo(nome, **conteudo):
	m = types.ModuleType(nome)
	m.__dict__.update(conteudo)
	sys.modules[nome] = m
	return m


# Como o addonHandler do NVDA: so o idioma pedido e, sem ele, o texto original.
builtins._ = gettext.translation("nvda", os.path.join(RAIZ, "locale"), [IDIOMA_INICIAL], fallback=True).gettext
_modulo("addonHandler", initTranslation=lambda: None)
_modulo("ui", message=lambda t, *a, **k: falas.append(t))
_modulo("languageHandler", getLanguage=lambda: IDIOMA[0])
_modulo("api", copyToClip=lambda t: copiados.append(t) or True)

from marketToolsLib import rede  # noqa: E402

HORA = 3600


def _ohlc(agora, atual, antigo, sete=None):
	"""30 dias: `sete` ate 7 dias atras, `antigo` ate 24 horas atras e `atual` depois."""
	sete = antigo if sete is None else sete
	base, saida = int(agora) // HORA * HORA, []
	for i in range(720, -1, -1):
		t = base - i * HORA
		idade = agora - t
		p = str(sete if idade >= 7 * 24 * HORA - 1800 else antigo if idade >= 24 * HORA - 1800 else atual)
		saida.append([t, p, p, p, p, p, "2.0", 5])
	return saida


class Internet:
	"""Responde no lugar de rede.baixar_json. `cair` simula falhas por pedaco do endereco."""

	def __init__(self, agora=time.time):
		self.agora, self.pedidos, self.cabecalhos, self.cair = agora, [], [], {}
		# pedido -> (codigo, agora, ha 24 horas, ha 7 dias)
		self.kraken = {
			"XBTEUR": ("XXBTZEUR", "40850", "42288", "42500"), "XBTUSD": ("XXBTZUSD", "43560", "45094", "45000"),
			"ETHEUR": ("XETHZEUR", "1260.77", "1297", "1284"), "ETHUSD": ("XETHZUSD", "1344", "1383", "1369"),
			"EURUSD": ("ZEURZUSD", "1.0663", "1.0663", "1.10"), "OKBUSD": ("OKBUSD", "50", "50", "55"),
			"LITEUR": ("LITEUR", "0.026", "0.026", "0.026"), "LITUSD": ("LITUSD", "0.027", "0.027", "0.027"),
			"NOVAEUR": ("NOVAEUR", "3.00", "3.1", "3.2"), "NOVAUSD": ("NOVAUSD", "3.20", "3.3", "3.4"),
			"DUSDEUR": ("DUSDEUR", "0.9378", "0.9378", "0.9378"), "DUSDUSD": ("DUSDUSD", "1.0", "1.0", "1.0"),
		}
		self.moedas = [  # id, sigla, nome, preco em euro, 24 horas em euro, posicao
			("bitcoin", "btc", "Bitcoin", 40852, -3.41, 1), ("ethereum", "eth", "Ethereum", 1261, -2.8, 2),
			("okb", "okb", "OKB", 46.9, 0.01, 30), ("lighter", "lit", "Lighter", 2.31, 5.6, 80),
			("binance-life", "币安人生", "币安人生 (BinanceLife)", 0.00001234, 1.2, 99), ("gato", "gat", "Gató", 0.5, 12.0, 100)]
		self.fora = [("nova", "nova", "Nova", 3.01, 1.0, 300), ("dolar-falso", "dusd", "Dólar Falso", 0.9378, 0.0, 400)]
		# pedido -> [(momento, preco)]: o preco vale daquele momento ate o proximo.
		self.passos = {}

	def __call__(self, url, cabecalhos=None, limite=15):
		self.pedidos.append(url)
		self.cabecalhos.append(cabecalhos)
		for parte, tipo in self.cair.items():
			if parte in url:
				raise rede.ErroFonte(tipo, "simulado em " + url)
		u = urllib.parse.urlsplit(url)
		q = dict(urllib.parse.parse_qsl(u.query))
		if "kraken" in u.netloc:
			r = self._kraken(u.path.rsplit("/", 1)[1], q)
		elif "coingecko" in u.netloc:
			r = self._gecko(u.path, q)
		elif "frankfurter" in u.netloc:
			r = self._frank(q)
		else:
			r = self._bcb(q)
		return json.loads(json.dumps(r), parse_float=Decimal)

	def _kraken(self, metodo, q):
		if metodo == "AssetPairs":
			r = {}
			for pedido, (codigo, *_resto) in self.kraken.items():
				base, cota = pedido[:-3], pedido[-3:]
				r[codigo] = {"altname": pedido, "wsname": base + "/" + cota, "status": "online"}
			return {"error": [], "result": r}
		nomes = q["pair"].split(",")
		if any(n not in self.kraken for n in nomes):
			return {"error": ["EQuery:Unknown asset pair"]}
		if metodo == "OHLC" and (nomes[0] in self.passos or q["interval"] != "60"):
			return {"error": [], "result": {self.kraken[nomes[0]][0]: self._velas(nomes[0], int(q["interval"]) * 60), "last": 1}}
		if metodo == "OHLC":
			codigo, atual, dia, semana = self.kraken[nomes[0]]
			return {"error": [], "result": {codigo: _ohlc(self.agora(), atual, dia, semana), "last": 1}}
		r = {}
		for n in nomes:
			codigo, p = self.kraken[n][0], self._atual(n)
			r[codigo] = {"a": [p, "1", "1"], "b": [p, "1", "1"], "c": [p, "0.1"], "v": ["1", "100"], "p": [p, p],
				"t": [1, 2], "l": ["1", str(Decimal(p) * 98 / 100)], "h": ["1", str(Decimal(p) * 102 / 100)], "o": "999999"}
		return {"error": [], "result": r}

	def _atual(self, pedido):
		passos = [p for t, p in self.passos.get(pedido, ()) if t <= self.agora()]
		return str(passos[-1]) if passos else self.kraken[pedido][1]

	def _velas(self, pedido, s):
		"""720 velas de `s` segundos, como a Kraken: a ultima ainda esta aberta."""
		agora, saida = self.agora(), []
		_codigo, atual, dia, semana = self.kraken[pedido]
		passos = self.passos.get(pedido) or [(0, semana), (agora - 7 * 24 * HORA + 1800, dia), (agora - 24 * HORA + 1800, atual)]
		for n in range(int(agora) // s - 719, int(agora) // s + 1):
			if (n + 1) * s <= passos[0][0]:
				continue  # a moeda ainda nao existia
			antes = [p for t, p in passos if t <= n * s] or [passos[0][1]]
			v = [Decimal(str(p)) for p in antes[-1:] + [p for t, p in passos if n * s < t < (n + 1) * s and t <= agora]]
			saida.append([n * s, str(v[0]), str(max(v)), str(min(v)), str(v[-1]), str(v[-1]), "1", 1])
		return saida

	def _gecko(self, caminho, q):
		fator = {"eur": 1, "usd": 1.0663, "brl": 6.5}[q.get("vs_currency", "eur")]
		todas = self.moedas + self.fora
		if caminho.endswith("/search"):
			return {"coins": [{"id": m[0]} for m in todas if q["query"].lower() in m[2].lower()]}
		if caminho.endswith("/simple/price"):
			m = next(m for m in todas if m[0] == q["ids"])
			return {m[0]: {"eur": m[3], "usd": m[3] * 1.0663}}
		if caminho.endswith("/market_chart"):
			a = self.agora()
			return {"prices": [[int((a - i * HORA) * 1000), 2.0 if i < 100 else 2.5] for i in range(192, -1, -1)]}
		lista = [m for m in todas if m[0] in q["ids"].split(",")] if "ids" in q else self.moedas
		quando = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(self.agora() - 60))
		return [{"id": i, "symbol": s, "name": n, "current_price": p * fator, "price_change_percentage_24h": v,
			"price_change_percentage_7d_in_currency": -7.42, "high_24h": p * fator * 1.02, "low_24h": p * fator * .98,
			"total_volume": 18200000000, "market_cap": 1200000000000, "market_cap_rank": pos, "last_updated": quando}
			for i, s, n, p, v, pos in lista]

	def _frank(self, q):
		taxas = {"BRL": 5.80, "EUR": 0.9378, "GBP": 0.78, "CAD": 1.4, "AUD": 1.5, "MXN": 18.1, "ARS": 1400, "COP": 4000,
			"CLP": 950, "PEN": 3.4, "UYU": 39}
		hoje = int(self.agora() // 86400)

		def dia(n):
			return time.strftime("%Y-%m-%d", time.gmtime(n * 86400))
		dias = [hoje - 1] if "from" not in q else [n for n in range(int((time.mktime(time.strptime(q["from"], "%Y-%m-%d"))) // 86400), hoje) if (n + 3) % 7 < 5]
		return [{"date": dia(n), "base": "USD", "quote": m, "rate": t if m != "BRL" or hoje - n < 5 else 5.0}
			for n in dias for m, t in taxas.items()]

	def _bcb(self, q):
		mes, d, ano = re.sub("'", "", q["@dataCotacao"]).split("-")
		import datetime as dt
		dia = dt.date(int(ano), int(mes), int(d))
		if dia.weekday() >= 5:
			return {"value": []}
		return {"value": [{"cotacaoVenda": 6.0, "tipoBoletim": "Abertura", "dataHoraCotacao": "%s 10:00:00.0" % dia},
			{"cotacaoVenda": 6.1234, "tipoBoletim": "Fechamento", "dataHoraCotacao": "%s 13:09:00.0" % dia}]}


class FilaImediata:
	"""No lugar de rede.Executor: faz tudo na hora, sem threads."""

	def __init__(self, nome, despachar):
		self.despachar = despachar

	def pedir(self, prioridade, tarefa, ao_fim):
		r = erro = None
		try:
			r = tarefa()
		except rede.ErroFonte as e:
			erro = e
		self.despachar(ao_fim, r, erro)

	def encerrar(self):
		pass
