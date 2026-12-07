# Editor de vídeos verticais (Reels, Shorts, TikTok) — instruções para o Claude Code

O usuário é advogado (igrejas evangélicas; cível, trabalhista e tributário) e grava vídeos
verticais de 1 a 3 minutos falando à câmera. Esta sessão do Claude Code é quem toma as
**decisões editoriais** (não há segunda chave de API). O código em `editor/` faz o trabalho
mecânico: transcrição local, montagem, composição, MP4 e verificação.

Execute os comandos a partir da raiz do projeto. No Windows: `editor.bat <comando>`
(usa o `.venv`); em outros sistemas: `python -m editor <comando>`.

## Quando o usuário escrever "Edite a gravação"

1. **Identificar o original**: `editor.bat entrada`. Um só vídeo → use-o. Vários → use o
   nome indicado (`-v "parte do nome"`); sem indicação, **pergunte qual editar**.
   Nunca altere nem mova o original. Nunca apague entregas anteriores.
2. **Preparar**: `editor.bat preparar -v NOME` (transcreve uma única vez; reaproveita
   `saida/<vídeo>/transcricao.json` em todas as versões e retomadas).
   Leia `saida/<vídeo>/transcricao.txt` e **olhe** `saida/<vídeo>/quadros/folha_contato.jpg`
   (Read na imagem) para conferir enquadramento, rotação e gestos.
3. **Corrigir a transcrição** antes de qualquer legenda: nomes, números, siglas (IPTU, ITBI,
   CNPJ), termos jurídicos e bíblicos. `editor.bat corrigir -v NOME --de "e tu" --para "IPTU"`
   (mantém os tempos). Frases partidas por engano: `--juntar F10,F11`. Pergunte ao usuário
   quando a palavra for duvidosa e decisiva.
4. **Decidir os formatos**. Sem formatos no pedido: escolha até **4** adequados à fala no
   primeiro lote (variando o que o espectador vê e a ordem da explicação). Com formatos:
   gere um MP4 por escolha. `editor.bat pedido "texto do usuário"` mostra como o pedido é lido.
   `editor.bat formatos` lista o catálogo ("listar formatos").
5. **Escrever um plano JSON por versão** em `saida/<vídeo>/planos/NN_nome.json`
   (esquema abaixo). `editor.bat rascunho -v NOME [--pedido "..."]` cria rascunhos
   heurísticos que **devem ser revisados** (campos `revisar`).
6. **Prévia** (opcional, "ver prévias"): `editor.bat previa -v NOME --versoes 03 --em 10 --segundos 4`
   → MP4 curto + PNG gerados pelo mesmo renderizador.
7. **Renderizar**: `editor.bat renderizar -v NOME --versoes 01,02` (só as pedidas).
   Um arquivo existente nunca é sobrescrito: a nova tentativa vira `_v2`, `_v3`...
8. **Verificar**: `editor.bat verificar -v NOME [--versoes ...]` e **olhe** as folhas
   `saida/<vídeo>/verificacao/<versão>/_folha.jpg` (quadros nos cortes e letreiros).
   Corrija e reexporte o que falhar.
9. **Entregar**: mostre a lista curta (`saida/<vídeo>/relatorio.md`): arquivo, duração e trechos
   usados, e os itens de **Conferir antes de publicar**. A publicação é do usuário.
10. **Pacote de postagem** (se pedido, "prepare a postagem"): `editor.bat pacote -v NOME --versoes 01`
   → `saida/<vídeo>/publicar/<versão>/` com MP4, `capa.jpg`, `titulo.txt`, `descricao.txt`,
   `legendas.srt` e `manifesto.json`. `--candidatas` lista quadros nítidos; `--capa-em 12.5` escolhe.
   Título vem de `titulo_postagem`/`gancho`/`letreiro_inicial`/`titulo` do plano (já validados) ou da
   1ª frase; descrição de `descricao`/`texto_postagem` (também validados frase a frase) ou da fala
   literal. B-roll: sem SRT (`"sem_fala": true` no manifesto).

## Regras editoriais (obrigatórias)

- Selecione e reordene **blocos completos** de fala (frases inteiras; use os IDs F01...).
- **Preserve negativas, exceções, condições, nomes e números.** Uma conclusão nunca vai sem a
  condição que a limita ("não paga, **desde que**..."). Se um tratamento distorcer a
  orientação, adapte-o ou omita e explique por quê.
- Letreiros e textos em tela: **fiéis ao que foi dito** (podem resumir, não acrescentar). Datas
  e números só se constarem da fala (o renderizador recusa números que não foram ditos).
- Legendas: só o que foi efetivamente dito (vêm das palavras da transcrição; não editar à mão).
- Caixinha de pergunta: pergunta curta respondida pela fala; criada pela edição → rótulo
  "PERGUNTA EDITORIAL", sem nome de seguidor e sem imitar mensagem recebida.
- Linha do tempo: datas só se ditas; sem datas, use nomes das etapas; explicação sem
  sequência → sugira a lousa.
- B-roll: só imagens próprias/licenciadas da pasta `apoio`. Faltando imagens, informe as
  cenas a gravar (`broll_cenas_a_gravar.txt`) e conclua os demais formatos. Cartões gráficos
  (`"variante": "cartoes"`) só se o usuário pedir.
- Lousa: no máximo ~6 palavras por item; reduza até ficar legível no celular.
- Conteúdo jurídico: não "melhore" a tese do usuário; não tire ressalvas.

### Fidelidade conferida pelo renderizador (`editor/fidelidade.py`)

Cada texto em tela (letreiro, gancho, painel, capa, páginas, `texto_postagem`...) é comparado com a
fala **exibida na montagem** — a frase vinculada (`frase`/`frases`/`suporte`) ou, sem vínculo, a frase
exibida mais parecida. **ERRO** (bloqueia): número/unidade que não está no trecho exibido ("30 dias"
quando o corte só tem "10 dias"; "30%" × "30 dias"), negativa omitida ou acrescentada sobre o mesmo
predicado, condição forte ("desde que", "exceto", "salvo", "se...") logo antes/depois da conclusão e
fora do corte, condições anunciadas ("existem condições") sem nenhuma delas no corte. **REVISAR**
(vai ao relatório): ressalva fraca ("mas...") fora do corte, lista de condições parcialmente cortada,
número dito sem a unidade. Condição em outra frase: `"condicoes": ["F12"]` no elemento. Rótulos de
interface ("1/3", "pág. 2") não são afirmações; elemento puramente visual: `"apresentacao": true`.
Cartões de número mostram o valor final desde o 1º quadro (`"contagem": true` só se pedido).

## Estilo dinâmico (retenção) — `"modelo": "dinamico"` ou `"dinamico": true` em outro modelo

Técnicas usadas por editores de vídeos curtos, implementadas em `editor/dinamico.py`:
gancho nos 3 s iniciais, legenda grande de 1–3 palavras com a palavra falada destacada e
palavras-chave coloridas (números, negativas, condições, siglas, vocabulário do perfil),
zoom ritmado a cada corte (≤ 1,5×), "punch" + flash + whoosh nas trocas de trecho, números
ditos em cartão animado, ícones (alerta automático em "atenção/cuidado/importante"),
imagens da pasta `apoio` (tela dividida ou cheia; sem plano, casa nome do arquivo com
palavra dita), barra de progresso, nome/cargo do `perfil.json` (`marca.nome`, `marca.cargo`),
realce leve de cor, efeitos sonoros sintetizados e música opcional (`apoio/trilha.*`, abaixada sob a voz).

No modelo `dinamico` (layout completo) o plano pode ter:
```json
"gancho": "Igreja paga IPTU?",               // fiel à fala; sem ele, usa a 1ª frase se ≤ 8 palavras
"elementos": [
  {"tipo": "icone", "icone": "check|x|alerta|documento|calendario|dinheiro|igreja", "frase": "F14", "palavra": "desde que"},
  {"tipo": "imagem", "arquivo": "templo.jpg", "frase": "F03", "palavra": "templo", "modo": "dividida|cheia|janela", "duracao": 2.6},
  {"tipo": "numero", "frase": "F09", "palavra": "116"},     // força o cartão (números de 2+ dígitos já saem sozinhos)
  {"tipo": "zoom", "frase": "F03", "palavra": "não paga", "ate_frase": "F03"}
],
"efeitos_sonoros": true, "musica": false,
"icones_automaticos": true, "imagens_automaticas": true, "gancho_automatico": true,
"dinamico": {"legenda": {"tamanho": 96}, "ritmo": {"punch": 0.1}, "flash": false}   // ajustes desta versão
```
Cuidados editoriais: ícone **check** só em conclusão que inclua a condição; **x** só onde a fala
nega; nunca um ícone que mude o sentido ("não paga" + check pode sugerir isenção total — avalie).
Imagens só próprias/licenciadas. Em outros modelos, `"dinamico": true` aplica só zoom ritmado,
barra, flash, realce e sons (sem mexer no layout).

## Pedidos frequentes

| Pedido | O que fazer |
|---|---|
| "Edite a gravação em lo-fi, caixinha de pergunta e tela dividida. Use o mesmo trecho nas três." | 3 planos com `"modo": "mesmo_trecho"` e **trechos e `corte_pausas` idênticos**; muda só a apresentação. |
| "Escolha a melhor abertura para cada versão" | Para cada plano, escolha o 1º trecho (pergunta, frase central ou conclusão com condição) e explique a escolha em `nota_editorial`. |
| "Refaça só a tela dividida com letras maiores" | `editor.bat ajustar tela_dividida legenda.tamanho=64 painel.tamanho_item=74` (fica salvo para as próximas) e `renderizar --versoes tela_dividida` (gera `_v2`). |
| "Refaça apenas a lousa com menos texto" | Edite os itens `lousa_*` do plano da lousa (menos palavras/itens) e renderize só ela. |
| "resposta primeiro com tela dividida" | `"modelo": "tela_dividida", "narrativa": "resposta_primeiro"`. |
| "estilo viral" / "mais dinâmico" / "com efeitos" | `"modelo": "dinamico"` com gancho fiel, ícones e imagens escolhidos pela fala. |
| "turbine a tela dividida" | o plano da tela dividida com `"dinamico": true`. |
| "lo-fi integral" | `"modelo": "lofi", "variante": "integral"` (toda a fala, só corte de pausas). |
| "Exporte também o carrossel" | plano `"modelo": "carrossel"` (PNG 1080×1350 numerados). |

Ajustes reutilizáveis por modelo ficam em `ajustes.json` (fonte, cor, posição, ritmo).
Identidade visual em `perfil.json` (cores, fontes, marca, vocabulário da transcrição).

## Esquema do plano (resumo)

```json
{
  "versao": "03_tela_dividida",
  "modelo": "tela_dividida",          // ver editor.bat formatos
  "variante": "rosto_cima",           // opcional, por modelo
  "narrativa": "abertura_central",    // abertura_central | resposta_primeiro | cronologica
  "modo": "mesmo_trecho",             // ou montagens_diferentes
  "nota_editorial": "por que esta ordem/abertura",
  "trechos": [                        // ORDEM FINAL; tempos no original
    {"frases": ["F01"], "papel": "pergunta"},
    {"frases": "F05-F09"},
    {"inicio": 77.1, "fim": 89.0}
  ],
  "corte_pausas": {"corte_pausas": true, "limite_pausa": 0.55, "respiro": 0.22},
  "letreiro_inicial": "Igreja paga IPTU?",
  "pergunta": "...",                  // caixinha
  "painel": {"tipo": "checklist", "titulo": "..."},   // tela_dividida: checklist|texto|comparacao|grafico
  "titulo": "...",                    // audiograma, lousa, linha do tempo
  "elementos": [                      // quando aparece: frase/palavra/em (tempo no original)
    {"tipo": "item", "frase": "F06", "palavra": "impostos", "texto": "Vale para impostos"},
    {"tipo": "zoom", "frase": "F03", "palavra": "não paga", "ate_frase": "F03"},
    {"tipo": "letreiro", "em": 41.2, "duracao": 2.5, "texto": "..."},
    {"tipo": "etapa" | "cartao", "frase": "F11", "texto": "...", "duracao": 2.6},   // miniaula
    {"tipo": "marco", "frase": "F04", "palavra": "1988", "data": "1988", "texto": "..."},
    {"tipo": "lousa_palavra" | "lousa_caixa", "frase": "F06", "texto": "...", "seta": true},
    {"tipo": "item", "coluna": "b", ...}                    // comparação
  ],
  "estilo": {"legenda": {"tamanho": 60}}   // ajuste só desta versão
}
```
B-roll: `frase_inicial`, `frases_tela`, `texto_postagem`, `cenas_sugeridas`, `imagens` (opcional).
Carrossel: `capa {titulo, subtitulo, foto_em}`, `paginas [{titulo, frase|frases|texto, citacao}]`, `fechamento`.

O renderizador recalcula os tempos de legendas e elementos após cada corte e grava o plano
renderizado (trechos, pedaços original→saída, recursos visuais com posição e tempo) em
`planos/renderizados/`.

## Qualidade

MP4 1080×1920, H.264 High yuv420p, AAC 48 kHz estéreo, cadência da gravação preservada,
voz normalizada a −14 LUFS (pico ≤ −1,5 dBTP), rotação do celular aplicada, margens para os
botões das redes (topo 230, base 420, direita 150 px), aproximações limitadas a 1,5× de
ampliação para manter nitidez. `verificar` confere tudo isso, decodifica até o fim e testa a
sincronia por correlação de áudio em cada corte.

Amostra de teste (quando `entrada` estiver vazia): `amostras/AMOSTRA DE TESTE – ...mp4`
(voz sintética, identificada na imagem; gerada por `ferramentas/gerar_amostra.py`).
