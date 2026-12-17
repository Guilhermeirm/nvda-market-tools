# -*- coding: utf-8 -*-
"""Cria o arquivo .nvda-addon na raiz do projeto. Uso:  py empacotar.py

So entra o que esta em PASTAS e ARQUIVOS: os README e tests ficam fora, e tambem
__pycache__ e .pyc."""
import os
import re
import zipfile

import idiomas

RAIZ = os.path.dirname(os.path.abspath(__file__))
PASTAS = ("globalPlugins", "marketToolsLib", "doc", "locale")
ARQUIVOS = ("manifest.ini", "LICENSE")
EXTENSOES = (".py", ".json", ".html", ".css", ".ini", ".mo", ".po")


def conteudo():
	saida = list(ARQUIVOS)
	for pasta in PASTAS:
		for atual, pastas, nomes in os.walk(os.path.join(RAIZ, pasta)):
			pastas[:] = sorted(p for p in pastas if p != "__pycache__")
			saida += [os.path.relpath(os.path.join(atual, n), RAIZ).replace(os.sep, "/")
				for n in sorted(nomes) if n.endswith(EXTENSOES)]
	return saida


def main():
	with open(os.path.join(RAIZ, "manifest.ini"), encoding="utf-8") as f:
		versao = re.search(r'^version = "?([^"\n]+)', f.read(), re.M).group(1)
	with open(os.path.join(RAIZ, "marketToolsLib", "__init__.py"), encoding="utf-8") as f:
		if 'VERSAO = "%s"' % versao not in f.read():
			raise SystemExit("A versao do manifest.ini e a de marketToolsLib/__init__.py sao diferentes.")
	faltam = {i: f for i, f in idiomas.atualizar().items() if f}
	if faltam:
		raise SystemExit("Textos sem traducao: %s. Rode py idiomas.py para ver quais." % ", ".join(
			"%s %d" % (i, len(f)) for i, f in faltam.items()))
	destino = os.path.join(RAIZ, "marketTools-%s.nvda-addon" % versao)
	with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
		for nome in conteudo():
			z.write(os.path.join(RAIZ, nome), nome)
	print("Criado: " + destino)


if __name__ == "__main__":
	main()
