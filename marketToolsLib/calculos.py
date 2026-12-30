# -*- coding: utf-8 -*-
# So contas, sem internet, telas nem relogio. Uma "vela" e o resumo de uma hora:
# (inicio, abertura, maxima, minima, fechamento, valor negociado).

import bisect
import datetime as dt

HORA = 3600
DIA = 86400


def variacao(novo, velho):
	"""Variacao em %. Os dois valores precisam estar NA MESMA MOEDA."""
	if not novo or not velho:
		return None
	return (novo / velho - 1) * 100


def valor_em(velas, quando):
	"""Preco num momento do passado, ou None se nao houver dado confiavel perto dele."""
	if not velas:
		return None
	i = bisect.bisect_right(velas, (quando, float("inf"))) - 1
	if i < 0:
		return velas[0][1] if velas[0][0] - quando <= HORA else None
	v = velas[i]
	depois = quando - v[0]
	if depois <= HORA / 2:
		return v[1]
	return v[4] if depois <= 4 * HORA else None


def ponto_em(pontos, quando):
	"""O mesmo para pontos (momento, preco)."""
	if not pontos:
		return None
	perto = min(pontos, key=lambda p: abs(p[0] - quando))
	return perto[1] if abs(perto[0] - quando) <= 2 * HORA else None


def taxa_em(serie, data):
	"""Ultima taxa publicada ate a data (texto AAAA-MM-DD): (data, taxa) ou None.
	Cobre fim de semana e feriado, mas nao um buraco de mais de uma semana."""
	i = bisect.bisect_right([s[0] for s in serie], data) - 1
	if i < 0:
		return None
	if (dt.date.fromisoformat(data) - dt.date.fromisoformat(serie[i][0])).days > 7:
		return None
	return serie[i]


def converter_velas(velas, fator_em):
	"""Converte cada hora com o cambio DAQUELA hora. None se faltar cambio em alguma."""
	saida = []
	for v in velas:
		f = fator_em(v[0])
		if f is None:
			return None
		saida.append((v[0],) + tuple(x * f for x in v[1:]))
	return saida


def desde(velas, quando):
	return velas[bisect.bisect_left(velas, (quando,)):]


def velas_de_pontos(pontos):
	"""Pontos soltos como velas sem maxima nem minima proprias e sem volume."""
	return [(t, p, p, p, p, None) for t, p in pontos]


def por_dia(velas, dias, agora):
	"""Junta as horas em dias do calendario do PC, do mais novo para o mais antigo.
	O primeiro e hoje, ainda incompleto."""
	hoje = dt.datetime.fromtimestamp(agora).date()
	grupos = {}
	for v in velas:
		dia = dt.datetime.fromtimestamp(v[0]).date()
		if 0 <= (hoje - dia).days < dias:
			grupos.setdefault(dia, []).append(v)
	saida = []
	for dia in sorted(grupos, reverse=True):
		g = grupos[dia]
		volumes = [v[5] for v in g]
		saida.append({
			"dia": dia, "hoje": dia == hoje, "abertura": g[0][1], "maxima": max(v[2] for v in g),
			"minima": min(v[3] for v in g), "fechamento": g[-1][4],
			"volume": None if None in volumes else sum(volumes),
		})
	return saida


# ---- Periodos longos e medias ------------------------------------------------

def no_passado(velas, quando, passo, tolerancia):
	"""Preco num momento antigo, com velas de `passo` segundos: a abertura ou o fechamento,
	o que estiver mais perto. None se as velas comecam depois dele: um periodo menor nunca
	passa pelo pedido."""
	i = bisect.bisect_right(velas, (quando, float("inf"))) - 1
	if i < 0:
		return None
	depois = quando - velas[i][0]
	if depois <= passo / 2:
		return velas[i][1]
	return velas[i][4] if depois <= passo + tolerancia else None


def dias_encerrados(velas, quantos, agora):
	"""Os ultimos `quantos` dias ja encerrados, sem o de hoje e sem buraco; None se faltar algum.
	O dia da Kraken comeca a meia-noite UTC."""
	hoje = int(agora) // DIA * DIA
	dias = [v for v in velas if v[0] < hoje][-quantos:]
	if len(dias) < quantos or dias[0][0] != hoje - quantos * DIA or dias[-1][0] != hoje - DIA:
		return None
	return dias


def converter_dia(v, na_abertura, no_fechamento):
	"""Um dia em outra moeda: abertura e fechamento com o cambio de cada um. A hora da maxima e
	da minima nao se sabe, entao elas usam o meio dos dois."""
	meio = (na_abertura + no_fechamento) / 2
	a, f = v[1] * na_abertura, v[4] * no_fechamento
	return (v[0], a, max(v[2] * meio, a, f), min(v[3] * meio, a, f), f, v[5] * meio)


def segunda_feira(dia):
	return dia - dt.timedelta(days=dia.weekday())


def primeiro_do_mes(dia):
	return dia.replace(day=1)


def primeiro_do_trimestre(dia):
	return dia.replace(month=(dia.month - 1) // 3 * 3 + 1, day=1)


def primeiro_do_ano(dia):
	return dia.replace(month=1, day=1)


def pior_queda(dias):
	"""Maior queda de um pico para um vale seguinte, em %: sempre <= 0, e 0 se o preco so
	subiu. `dias` vem de por_dia() ou agrupar(), do mais novo para o mais antigo."""
	if not dias:
		return None
	ordenados = list(reversed(dias))  # do mais antigo para o mais novo
	pico, queda = ordenados[0]["maxima"], 0
	for d in ordenados:
		pico = max(pico, d["maxima"])
		queda = min(queda, variacao(d["minima"], pico))
	return queda


def preco_em(velas, quando):
	"""Abertura da vela vigente em `quando` (unix), ou None se nao tiver vela ate la. `velas`
	vem de fontes.Kraken.velas(), ja ordenadas por inicio."""
	anteriores = [v for v in velas if v[0] <= quando]
	return anteriores[-1][1] if anteriores else None


def resultado_de_compra(investido, preco_compra, preco_venda, taxa):
	"""Quanto sobraria comprando com `investido` e vendendo tudo, com `taxa` (fracao de 0 a 1)
	descontada na compra e na venda."""
	quantidade = investido * (1 - taxa) / preco_compra
	return quantidade * preco_venda * (1 - taxa)


def resultado_de_compras_mensais(mensal, dias, preco_venda, taxa):
	"""Uma compra de `mensal` no primeiro dia de cada mes ja agrupado, pela abertura de cada
	um, com `taxa` (fracao de 0 a 1) descontada em cada compra e na venda final.
	(investido no total, preco medio pago, resultado vendendo tudo agora)."""
	quantidade = sum(mensal * (1 - taxa) / d["abertura"] for d in dias)
	investido = mensal * len(dias)
	preco_medio = investido / quantidade if quantidade else None
	return investido, preco_medio, quantidade * preco_venda * (1 - taxa)


def agrupar(dias, comeco_do_grupo, hoje, tipo):
	"""Junta dias [(data, abertura, maxima, minima, fechamento, volume)] por semana ou por mes,
	do mais novo para o mais antigo. Guarda em que dia foram a maxima e a minima."""
	grupos = {}
	for d in dias:
		grupos.setdefault(comeco_do_grupo(d[0]), []).append(d)
	saida = []
	for comeco in sorted(grupos, reverse=True):
		g = grupos[comeco]
		alto, baixo = max(g, key=lambda d: d[2]), min(g, key=lambda d: d[3])
		saida.append({
			"tipo": tipo, "dia": g[0][0], "fim": g[-1][0], "inteiro": g[0][0] == comeco,
			"hoje": comeco_do_grupo(hoje) == comeco,
			"abertura": g[0][1], "maxima": alto[2], "dia_max": alto[0], "minima": baixo[3], "dia_min": baixo[0],
			"fechamento": g[-1][4], "volume": None if None in [d[5] for d in g] else sum(d[5] for d in g),
		})
	return saida
