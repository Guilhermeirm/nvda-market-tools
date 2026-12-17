# -*- coding: utf-8 -*-
"""Traducoes. Uso:  py idiomas.py

Le os textos do codigo, que estao em ingles, e atualiza locale/<idioma>/LC_MESSAGES/nvda.po:
guarda as traducoes que existem, acrescenta os textos novos com traducao vazia, tira os que
sairam do codigo e gera os .mo que o NVDA usa. No fim, diz o que falta traduzir."""
import ast
import os
import struct

RAIZ = os.path.dirname(os.path.abspath(__file__))
IDIOMAS = ("pt_BR", "es")
PLURAL = {"pt_BR": "nplurals=2; plural=(n > 1);", "es": "nplurals=2; plural=(n != 1);"}


def arquivos():
	pasta = os.path.join(RAIZ, "marketToolsLib")
	return [os.path.join(pasta, n) for n in sorted(os.listdir(pasta)) if n.endswith(".py")] + [
		os.path.join(RAIZ, "globalPlugins", "marketTools.py")]


def textos():
	"""{texto: comentario para quem traduz}, na ordem em que aparecem."""
	saida = {}
	for caminho in arquivos():
		with open(caminho, encoding="utf-8") as f:
			codigo = f.read()
		linhas = codigo.split("\n")
		chamadas = [n for n in ast.walk(ast.parse(codigo)) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_"]
		for n in sorted(chamadas, key=lambda n: (n.lineno, n.col_offset)):
			if not isinstance(n.args[0], ast.Constant):
				raise SystemExit("%s, linha %d: _() precisa de um texto fixo" % (caminho, n.lineno))
			antes = linhas[n.lineno - 2].strip()
			nota = antes.split(":", 1)[1].strip() if antes.startswith("# Translators:") else ""
			saida[n.args[0].value] = saida.get(n.args[0].value) or nota
	return saida


def caminho_po(idioma):
	return os.path.join(RAIZ, "locale", idioma, "LC_MESSAGES", "nvda.po")


def ler_po(caminho):
	"""{texto: traducao}"""
	saida, atual, campo = {}, {}, None
	if not os.path.exists(caminho):
		return saida
	with open(caminho, encoding="utf-8") as f:
		for linha in list(f) + ["\n"]:
			linha = linha.strip()
			if linha.startswith(("msgid ", "msgstr ")):
				campo, linha = linha.split(" ", 1)
				atual[campo] = ""
			if linha.startswith('"'):
				atual[campo] += ast.literal_eval(linha)
			elif not linha:
				if atual.get("msgid"):
					saida[atual["msgid"]] = atual.get("msgstr", "")
				atual = {}
	return saida


def _aspas(texto):
	return '"%s"' % texto.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def cabecalho(idioma):
	return ("Project-Id-Version: marketTools\nLanguage: %s\nMIME-Version: 1.0\n"
		"Content-Type: text/plain; charset=UTF-8\nContent-Transfer-Encoding: 8bit\nPlural-Forms: %s\n" % (
			idioma, PLURAL[idioma]))


def gravar_po(idioma, traducoes, notas):
	os.makedirs(os.path.dirname(caminho_po(idioma)), exist_ok=True)
	partes = ['msgid ""\nmsgstr ""\n' + "\n".join(_aspas(l + "\n") for l in cabecalho(idioma).splitlines())]
	for texto, nota in notas.items():
		partes.append(("#. %s\n" % nota if nota else "") + "msgid %s\nmsgstr %s" % (
			_aspas(texto), _aspas(traducoes.get(texto, ""))))
	with open(caminho_po(idioma), "w", encoding="utf-8", newline="\n") as f:
		f.write("\n\n".join(partes) + "\n")


def gravar_mo(idioma, traducoes):
	"""Formato .mo do gettext: indices, textos em ordem e traducoes."""
	pares = sorted((k.encode(), v.encode()) for k, v in dict(traducoes, **{"": cabecalho(idioma)}).items() if v)
	n, inicio = len(pares), 28 + 16 * len(pares)
	indices, corpo = ([], []), b""
	for lado in (0, 1):
		for p in pares:
			indices[lado].append(struct.pack("<II", len(p[lado]), inicio + len(corpo)))
			corpo += p[lado] + b"\0"
	with open(caminho_po(idioma)[:-2] + "mo", "wb") as f:
		f.write(struct.pack("<7I", 0x950412DE, 0, n, 28, 28 + 8 * n, 0, 0) + b"".join(indices[0] + indices[1]) + corpo)


def atualizar():
	"""Devolve {idioma: textos sem traducao}."""
	notas, faltam = textos(), {}
	for idioma in IDIOMAS:
		antigas = ler_po(caminho_po(idioma))
		traducoes = {t: antigas.get(t, "") for t in notas}
		gravar_po(idioma, traducoes, notas)
		gravar_mo(idioma, traducoes)
		faltam[idioma] = [t for t, v in traducoes.items() if not v]
	return faltam


if __name__ == "__main__":
	for idioma, faltam in atualizar().items():
		print("%s: %s" % (idioma, "completo" if not faltam else "faltam %d:" % len(faltam)))
		for t in faltam:
			print("  " + t)
