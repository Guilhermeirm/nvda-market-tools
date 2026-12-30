# -*- coding: utf-8 -*-
# Fontes de dados. Cada classe conversa com um site e devolve dados ja limpos, com
# Decimal. Nenhuma conhece as telas. Todas tem `nome`, `chave_fila` e `_baixar`, que
# respeita o ritmo da fonte; para acrescentar outra, herde de Fonte.

import datetime as dt
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from . import rede
from .rede import ErroFonte, Ritmo

UTC = dt.timezone.utc
BRASILIA = dt.timezone(dt.timedelta(hours=-3))
FIAT = ("USD", "EUR", "BRL", "GBP", "CAD", "AUD", "MXN", "ARS", "COP", "CLP", "PEN", "UYU")
# Moedas que o Banco Central publica no recurso CotacaoMoedaDia, entre as de cima.
PTAX = ("USD", "EUR", "GBP", "CAD", "AUD")


def decimal(valor):
	"""Decimal, ou None se nao for numero."""
	if valor is None or isinstance(valor, bool):
		return None
	try:
		d = Decimal(valor) if not isinstance(valor, float) else Decimal(repr(valor))
	except (InvalidOperation, TypeError, ValueError):
		return None
	return d if d.is_finite() else None


def preco(valor):
	"""Como decimal(), mas um preco zero ou negativo vale como ausente."""
	d = decimal(valor)
	return d if d is not None and d > 0 else None


class Fonte:
	nome = ""
	chave_fila = ""
	ritmo = None
	limite = 15

	def _baixar(self, url, cabecalhos=None):
		if self.ritmo:
			self.ritmo.esperar()
		return rede.baixar_json(url, cabecalhos, self.limite)


class Kraken(Fonte):
	nome = "Kraken"
	chave_fila = "kraken"
	URL = "https://api.kraken.com/0/public/"
	EURUSD = ("EURUSD", "ZEURZUSD")  # como se pede e como volta
	# A Kraken usa siglas proprias para estas duas.
	TROCA = {"XBT": "BTC", "XDG": "DOGE"}

	def __init__(self):
		self.ritmo = Ritmo(1, 1.1)

	def _consultar(self, caminho):
		r = self._baixar(self.URL + caminho)
		if not isinstance(r, dict):
			raise ErroFonte("resposta", "Kraken sem objeto em " + caminho)
		# O erro vem com HTTP 200: sem esta conferencia passaria por resposta boa.
		erros = [str(e) for e in r.get("error") or []]
		graves = [e for e in erros if not e.startswith("W")]
		if graves:
			texto = "; ".join(graves) + " em " + caminho
			if "Rate limit" in texto or "Too many requests" in texto:
				raise ErroFonte("limite", texto, 60)
			if "Unknown asset pair" in texto:
				raise ErroFonte("inexistente", texto)
			raise ErroFonte("resposta", texto)
		if not isinstance(r.get("result"), dict):
			raise ErroFonte("resposta", "Kraken sem result em " + caminho)
		return r["result"]

	def ticker(self, pedidos):
		"""Precos de varios pares: {codigo: {...}}. Um par desconhecido faz a Kraken
		recusar a consulta inteira; nesse caso divide ao meio ate isolar o culpado."""
		pedidos = sorted(set(pedidos))
		saida = {}
		for i in range(0, len(pedidos), 50):
			saida.update(self._ticker(pedidos[i:i + 50]))
		return saida

	def _ticker(self, pedidos):
		try:
			bruto = self._consultar("Ticker?pair=" + ",".join(pedidos))
		except ErroFonte as e:
			if e.tipo != "inexistente":
				raise
			if len(pedidos) == 1:
				return {}
			meio = len(pedidos) // 2
			saida = self._ticker(pedidos[:meio])
			saida.update(self._ticker(pedidos[meio:]))
			return saida
		return {codigo: t for codigo, t in ((c, self._preco(p)) for c, p in bruto.items()) if t}

	@staticmethod
	def _preco(p):
		ultimo, compra, venda = preco(p["c"][0]), preco(p["b"][0]), preco(p["a"][0])
		meio = (compra + venda) / 2 if compra and venda else None
		if ultimo is None and meio is None:
			return None
		return {
			"ultimo": ultimo or meio, "meio": meio or ultimo,
			# "compra" e "venda" sao do ponto de vista de quem esta do outro lado do negocio:
			# ao vender, eu recebo o preco de "compra" (b[0]); ao comprar, eu pago o de "venda" (a[0]).
			"compra": compra or ultimo, "venda": venda or ultimo,
			# O segundo valor e o das ultimas 24 horas; o primeiro, o do dia.
			"max24": preco(p["h"][1]), "min24": preco(p["l"][1]),
			"volume24": (decimal(p["v"][1]) or Decimal(0)) * (decimal(p["p"][1]) or Decimal(0)),
		}

	def velas(self, pedido, intervalo=60):
		"""As 720 velas mais novas; sem `intervalo`, cerca de 30 dias hora a hora: [(inicio, abertura, maxima, minima, fechamento,
		valor negociado)], na moeda do par."""
		r = self._consultar("OHLC?pair=%s&interval=%d" % (pedido, intervalo))
		bruto = next((v for k, v in r.items() if k != "last"), None)
		if bruto is None:
			raise ErroFonte("resposta", "OHLC sem dados de " + pedido)
		saida = []
		for v in bruto:
			a, mx, mn, f = (preco(x) for x in v[1:5])
			if None not in (a, mx, mn, f):
				saida.append((int(v[0]), a, mx, mn, f, (decimal(v[5]) or 0) * (decimal(v[6]) or 0)))
		return sorted(saida)

	def pares(self):
		"""{(sigla, moeda): (codigo, pedido)} dos pares ativos em euro e em dolar."""
		saida = {}
		for codigo, par in self._consultar("AssetPairs").items():
			if "/" in par.get("wsname", "") and par.get("status", "online") == "online":
				base, cota = par["wsname"].split("/")
				if cota in ("EUR", "USD"):
					saida[(self.TROCA.get(base, base).upper(), cota)] = (codigo, par["altname"])
		return saida


class CoinGecko(Fonte):
	nome = "CoinGecko"
	chave_fila = "coingecko"
	URL = "https://api.coingecko.com/api/v3/"

	def __init__(self, chave=""):
		self.chave = ""
		self.trocar_chave(chave)

	def trocar_chave(self, chave):
		self.chave = (chave or "").strip()
		self.ritmo = Ritmo(25 if self.chave else 5, 60)

	def _consultar(self, caminho):
		return self._baixar(self.URL + caminho, {"x-cg-demo-api-key": self.chave} if self.chave else None)

	@staticmethod
	def _linha(m):
		momento = None
		try:
			momento = dt.datetime.strptime(m["last_updated"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC).timestamp()
		except (KeyError, TypeError, ValueError):
			pass
		return {
			"id": m["id"], "sigla": m["symbol"].upper(), "nome": m["name"],
			"preco": preco(m.get("current_price")), "var24": decimal(m.get("price_change_percentage_24h")),
			"max24": preco(m.get("high_24h")), "min24": preco(m.get("low_24h")),
			"volume24": preco(m.get("total_volume")), "valor_mercado": preco(m.get("market_cap")),
			"posicao": m.get("market_cap_rank"), "momento": momento,
		}

	def _mercado(self, resto):
		r = self._consultar("coins/markets?" + resto)
		if not isinstance(r, list):
			raise ErroFonte("resposta", "coins/markets sem lista")
		return [self._linha(m) for m in r]

	def maiores(self, moeda):
		linhas = self._mercado("vs_currency=%s&order=market_cap_desc&per_page=100&page=1" % moeda.lower())
		if not linhas:
			raise ErroFonte("resposta", "coins/markets vazio")
		return linhas

	def por_ids(self, moeda, ids):
		return self._mercado("vs_currency=%s&order=market_cap_desc&per_page=100&page=1&ids=%s" % (
			moeda.lower(), quote(",".join(ids), safe=",")))

	def buscar(self, texto):
		"""Ids das primeiras moedas encontradas."""
		return [c["id"] for c in self._consultar("search?query=" + quote(texto, safe=""))["coins"][:20]]

	def pontos(self, id_moeda, moeda):
		"""Precos dos ultimos dias, um por hora: [(segundos, preco)]."""
		r = self._consultar("coins/%s/market_chart?vs_currency=%s&days=8" % (quote(id_moeda, safe=""), moeda.lower()))
		pares = ((int(t) // 1000, preco(v)) for t, v in r["prices"])
		return sorted((t, v) for t, v in pares if v)

	def euro_e_dolar(self, id_moeda):
		r = self._consultar("simple/price?ids=%s&vs_currencies=eur,usd" % quote(id_moeda, safe=""))
		p = r.get(id_moeda) or {}
		return {"EUR": preco(p.get("eur")), "USD": preco(p.get("usd"))}


class Frankfurter(Fonte):
	nome = "Frankfurter"
	chave_fila = "frankfurter"
	URL = "https://api.frankfurter.dev/v2/rates?base=USD&quotes=" + ",".join(m for m in FIAT if m != "USD")

	def _linhas(self, url):
		r = self._baixar(url)
		if not isinstance(r, list):
			raise ErroFonte("resposta", "Frankfurter sem lista")
		for i in r:
			taxa = preco(i["rate"])
			if i["base"] == "USD" and i["quote"] in FIAT and taxa:
				yield i["quote"], dt.date.fromisoformat(i["date"]).isoformat(), taxa

	def atual(self):
		"""{moeda: (quantas valem 1 dolar, data)}"""
		saida = {m: (taxa, data) for m, data, taxa in self._linhas(self.URL)}
		if not saida:
			raise ErroFonte("resposta", "Frankfurter vazia")
		return saida

	def serie(self, desde):
		"""{moeda: [(data, quantas valem 1 dolar)]} de `desde` ate hoje."""
		saida = {}
		for m, data, taxa in self._linhas(self.URL + "&from=" + desde):
			saida.setdefault(m, []).append((data, taxa))
		if not saida:
			raise ErroFonte("resposta", "Frankfurter sem historico")
		return {m: sorted(v) for m, v in saida.items()}


class BancoCentral(Fonte):
	nome = "Banco Central do Brasil"
	chave_fila = "bcb"
	limite = 30
	URL = ("https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
		"CotacaoMoedaDia(moeda=@moeda,dataCotacao=@dataCotacao)?@moeda='%s'&@dataCotacao='%s'&$format=json")

	def ptax(self, moeda, hoje=None):
		"""Ultimo boletim: quantos reais vale uma unidade da moeda."""
		hoje = hoje or dt.datetime.now(BRASILIA).date()
		for atras in range(11):  # fim de semana e feriado vem vazios
			dia = hoje - dt.timedelta(days=atras)
			valores = self._baixar(self.URL % (moeda, dia.strftime("%m-%d-%Y")))["value"]
			if valores:
				u = valores[-1]
				venda = preco(u["cotacaoVenda"])
				if venda is None:
					raise ErroFonte("resposta", "PTAX sem cotacaoVenda")
				return {"venda": venda, "boletim": str(u.get("tipoBoletim") or ""),
					"data": u["dataHoraCotacao"][:10], "hora": u["dataHoraCotacao"][11:16]}
		raise ErroFonte("resposta", "PTAX sem boletim em 10 dias")
