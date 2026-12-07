# Editor local de vídeos verticais — Reels, Shorts e TikTok

Edita uma gravação vertical sua (1–3 min, falando à câmera) em várias versões 9:16
(1080×1920, H.264, AAC 48 kHz), tudo no seu computador: transcrição local em português
(faster-whisper, roda em CPU), montagem e composição com FFmpeg/Python. As decisões
editoriais são tomadas pelo Claude Code na própria sessão (ver `CLAUDE.md`), sem outra chave de API.

## Instalação no Windows

1. Clone/baixe este repositório numa pasta (pode ter espaços e acentos).
2. Dê dois cliques em **`instalar.bat`**. Ele:
   - procura o Python 3.10–3.13 (se faltar, mostra o comando `winget` para instalar);
   - cria o ambiente `.venv` e instala `requirements.txt`;
   - baixa o FFmpeg/ffprobe para `ferramentas\ffmpeg` se não estiverem no PATH;
   - baixa o modelo de transcrição (`medium`, ~1,5 GB, uma vez só; depois funciona offline).
     Para um modelo menor e mais rápido: `instalar.bat -Modelo small`.
3. Teste: `editor.bat formatos`.

**Passos que dependem de você:** ter o Python instalado (o instalador avisa), permitir o
download do FFmpeg e do modelo na primeira vez, e preencher `perfil.json` com suas cores,
fontes, nome/@ e o vocabulário que costuma usar (melhora a transcrição).

## Uso pelo aplicativo (janelas)

Abra o atalho **Editor de Videos** na área de trabalho (criado pelo `instalar.bat`) ou dê dois
cliques em `Editor de Videos.bat` nesta pasta.

1. **Vídeo gravado** — escolha da lista (pasta `entrada`) ou clique em *Procurar vídeo…*
   (o arquivo é copiado para `entrada`; o original não é alterado).
2. **Transcrição** — clique em *Transcrever*, leia o texto e corrija nomes, siglas e números
   em *trocar … por …* (os tempos são mantidos; as legendas saem desse texto).
3. **Formatos** — marque um ou mais (cada um vira um MP4), escolha a variante, a ordem da
   explicação e se todos usam o mesmo trecho. Clique em *Gerar vídeos*.
   - *Automático*: o editor escolhe trechos e letreiros sozinho (recortes literais da fala).
     Confira os letreiros e a ordem antes de publicar.
   - *Claude Code*: o pedido vai para o Claude Code, que revisa abertura, ressalvas e textos
     conforme o `CLAUDE.md` (se o Claude Code não estiver instalado, o pedido é copiado
     para você colar nele).
4. *Abrir vídeos prontos* abre `saida\<vídeo>\videos`. Versões novas nunca apagam as anteriores.
5. *Preparar postagem* — escolha as versões e a capa (*Sugerir capas* mostra os quadros mais
   nítidos da gravação, sem legendas; ou digite outro instante). Para cada versão sai
   `saida\<vídeo>\publicar\<versão>\` com o MP4, `capa.jpg`, `titulo.txt`, `descricao.txt`,
   `legendas.srt` (UTF-8, do que foi dito, nos tempos do vídeo final) e `manifesto.json`
   (verificações). B-roll sem fala sai sem `.srt`. A publicação continua sendo sua.

Textos em tela são conferidos com a fala **que aparece no vídeo** (não com a gravação inteira):
número, unidade, negativa e condição. Contradição verificável impede a renderização; caso duvidoso
aparece no `relatorio.md` em **Conferir antes de publicar**.

## Uso diário (no Claude Code, nesta pasta)

1. Coloque a gravação em `entrada\`.
2. Escreva no chat: **“Edite a gravação”** — ou, por exemplo:
   - “Edite a gravação em lo-fi, caixinha de pergunta e tela dividida. Use o mesmo trecho nas três.”
   - “Resposta primeiro com tela dividida, e uma lousa no quadro-negro.”
   - “Escolha a melhor abertura para cada versão.”
   - “Refaça só a tela dividida com letras maiores.” / “Refaça apenas a lousa com menos texto.”
   - “Listar formatos” / “Ver prévias” / “Exporte também o carrossel.”
3. As entregas ficam em `saida\<nome do vídeo>\videos\` com `relatorio.md` (versões,
   duração e trechos usados). Nada é sobrescrito: refações viram `_v2`, `_v3`.

## Formatos disponíveis

Fala direta · Lo-fi (curto/integral) · Caixinha de pergunta · Tela dividida (rosto em cima/embaixo;
checklist, texto, comparação, gráfico) · Tela duplicada · B-roll sem fala (pasta `apoio`) ·
Audiograma (3 disposições) · Linha do tempo (fala em cima, embaixo, círculo, tela cheia) ·
Lousa (fundo claro, quadro-negro com rosto em círculo, caderno) · Miniaula visual ·
Carrossel (PNG 1080×1350). Narrativas combináveis: abertura central, resposta primeiro, ordem original.

## Comandos (para referência)

```
editor.bat formatos | entrada
editor.bat preparar   -v "nome"            transcrição + quadros (uma vez)
editor.bat corrigir   -v "nome" --de "e tu" --para "IPTU"
editor.bat rascunho   -v "nome" --pedido "lo-fi, caixinha e tela dividida, mesmo trecho"
editor.bat previa     -v "nome" --versoes 03 --em 10 --segundos 4
editor.bat renderizar -v "nome" --versoes 01,03
editor.bat verificar  -v "nome"
editor.bat pacote     -v "nome" --versoes 01 [--capa-em 12.5] [--candidatas]   pasta de postagem
editor.bat ajustar tela_dividida legenda.tamanho=64 painel.tamanho_item=74
```

## Estrutura

```
entrada/   originais (nunca alterados)        apoio/   imagens próprias/licenciadas p/ B-roll
saida/<vídeo>/ transcricao.json|txt, quadros/, planos/*.json, planos/renderizados/,
               videos/*.mp4, previas/, carrossel/, verificacao/, publicar/, relatorio.md
editor/    código (Python)                    perfil.json  identidade visual
ajustes.json  ajustes por modelo (criado ao usar "ajustar")
amostras/  amostra de teste sintética (identificada) usada no teste de aceite
tests/     testes automáticos (python -m unittest discover -s tests)
```
