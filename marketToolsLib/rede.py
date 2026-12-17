# -*- coding: utf-8 -*-
# Acesso a internet. Nada aqui roda na thread principal do NVDA, a nao ser
# Executor.pedir, que so coloca a tarefa na fila.

import collections
import http.client
import itertools
import json
import queue
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from decimal import Decimal

from . import VERSAO

try:
	from logHandler import log
except ImportError:  # fora do NVDA, nos testes
	import logging
	log = logging.getLogger("marketTools")

AGENTE = "Mozilla/5.0 MarketTools/" + VERSAO
TAMANHO_MAXIMO = 10 * 1024 * 1024


class ErroFonte(Exception):
	"""Falha de uma fonte. `tipo` decide a mensagem falada; `detalhe` vai para o registro.

	Tipos: conexao, tempo, certificado, limite, chave, http, resposta, inexistente."""

	def __init__(self, tipo, detalhe="", espera=0):
		super().__init__("%s: %s" % (tipo, detalhe))
		self.tipo, self.detalhe, self.espera = tipo, detalhe, espera


def _constante_invalida(nome):
	raise ValueError("numero invalido: " + nome)


def _espera(cabecalhos):
	try:
		return max(0, min(900, int(cabecalhos.get("Retry-After", 60))))
	except (TypeError, ValueError, AttributeError):
		return 60


def baixar_json(url, cabecalhos=None, limite=15):
	"""Baixa e interpreta um JSON. Numeros com virgula viram Decimal, sem perder casas.
	Os cabecalhos nunca entram no detalhe do erro, porque podem ter a chave."""
	todos = {"User-Agent": AGENTE, "Accept": "application/json"}
	todos.update(cabecalhos or {})
	try:
		with urllib.request.urlopen(urllib.request.Request(url, headers=todos), timeout=limite) as r:
			bruto = r.read(TAMANHO_MAXIMO + 1)
		if len(bruto) > TAMANHO_MAXIMO:
			raise ValueError("resposta grande demais")
		return json.loads(bruto.decode("utf-8"), parse_float=Decimal, parse_constant=_constante_invalida)
	except urllib.error.HTTPError as e:
		detalhe = "HTTP %d em %s" % (e.code, url)
		if e.code == 429:
			raise ErroFonte("limite", detalhe, _espera(e.headers)) from None
		if e.code in (401, 403) and cabecalhos:
			raise ErroFonte("chave", detalhe) from None
		raise ErroFonte("inexistente" if e.code == 404 else "http", detalhe) from None
	except (OSError, http.client.HTTPException) as e:  # URLError e TimeoutError sao OSError
		motivo = getattr(e, "reason", e)
		if isinstance(motivo, (TimeoutError, socket.timeout)):
			tipo = "tempo"
		elif isinstance(motivo, ssl.SSLCertVerificationError):
			tipo = "certificado"
		else:
			tipo = "conexao"
		raise ErroFonte(tipo, "%s: %s em %s" % (type(motivo).__name__, motivo, url)) from None
	except ValueError as e:
		raise ErroFonte("resposta", "%s em %s" % (e, url)) from None


class Ritmo:
	"""No maximo `vezes` consultas a cada `periodo` segundos.

	Espera pouco em silencio; se a espera passar de `paciencia`, avisa que o limite
	foi atingido em vez de deixar a pessoa sem resposta."""

	def __init__(self, vezes, periodo, paciencia=5, relogio=time.monotonic, dormir=time.sleep):
		self.vezes, self.periodo, self.paciencia = vezes, periodo, paciencia
		self._relogio, self._dormir = relogio, dormir
		self._feitas = collections.deque()
		self._trava = threading.Lock()

	def esperar(self):
		with self._trava:
			agora = self._relogio()
			while self._feitas and agora - self._feitas[0] >= self.periodo:
				self._feitas.popleft()
			if len(self._feitas) >= self.vezes:
				falta = self.periodo - (agora - self._feitas[0])
				if falta > self.paciencia:
					raise ErroFonte("limite", "limite proprio de consultas", int(falta) + 1)
				self._dormir(falta)
				self._feitas.popleft()
			self._feitas.append(self._relogio())


class Executor:
	"""Uma thread com fila de prioridade (0 e o mais urgente). Ha um por fonte, para
	que uma fonte lenta nao atrase as outras. O resultado volta por `despachar`, que
	no NVDA e wx.CallAfter: por isso os dados so mudam na thread principal."""

	def __init__(self, nome, despachar):
		self._nome, self._despachar = nome, despachar
		self._fila = queue.PriorityQueue()
		self._ordem = itertools.count()
		self._thread = None
		self._fim = False

	def pedir(self, prioridade, tarefa, ao_fim):
		if self._fim:
			return
		self._fila.put((prioridade, next(self._ordem), tarefa, ao_fim))
		if self._thread is None:
			self._thread = threading.Thread(target=self._rodar, name="marketTools." + self._nome, daemon=True)
			self._thread.start()

	def _rodar(self):
		while True:
			tarefa, ao_fim = self._fila.get()[2:]
			if self._fim:
				return
			resultado = erro = None
			try:
				resultado = tarefa()
			except ErroFonte as e:
				erro = e
			except Exception as e:  # resposta com formato inesperado
				log.warning("Market Tools: unexpected data from %s", self._nome, exc_info=True)
				erro = ErroFonte("resposta", "%s: %s" % (type(e).__name__, e))
			if not self._fim:
				self._despachar(ao_fim, resultado, erro)

	def encerrar(self):
		self._fim = True
		self._fila.put((-1, next(self._ordem), None, None))
