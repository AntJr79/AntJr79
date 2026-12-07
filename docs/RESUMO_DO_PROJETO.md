# Editor local de vídeos verticais (Reels, Shorts, TikTok) — resumo do projeto

Documento para revisão externa (ex.: pedir a outra IA sugestões de novas implementações).
Estado em 07/12/2026. Repositório: GitHub `AntJr79/AntJr79`, branch `claude/video-editor-reels-shorts-b10h4c`.

## 1. Objetivo e contexto

- Usuário: advogado que atende igrejas evangélicas (cível, trabalhista e tributário).
- Ele grava vídeos verticais de 1 a 3 minutos, falando para a câmera do celular, e quer
  transformá-los em vídeos editados para Instagram Reels, YouTube Shorts e TikTok.
- Tudo roda **localmente no PC com Windows**. Não há assinatura de editor online nem API paga.
- As decisões editoriais finas podem ser tomadas pelo **Claude Code**, que segue as regras do
  arquivo `CLAUDE.md`, ou por um **modo automático** heurístico.
- A publicação nas redes é feita manualmente pelo usuário.

## 2. Requisitos essenciais (regras do usuário)

**Preservação dos arquivos**
- O vídeo original nunca é alterado nem movido.
- Entregas anteriores nunca são sobrescritas: uma nova tentativa gera `_v2`, `_v3`...

**Fidelidade jurídica**
- Preservar negativas, exceções, condições, nomes e números.
- Uma conclusão nunca aparece sem a condição que a limita ("não paga, desde que...").
- Textos em tela fiéis ao que foi dito: podem resumir, não podem acrescentar.
- Número que não foi dito é recusado pelo renderizador.
- Legendas contêm só o que foi efetivamente falado e vêm da transcrição.
- "Caixinha de pergunta" criada pela edição recebe o rótulo "PERGUNTA EDITORIAL" e nunca imita
  mensagem de seguidor.

**Imagens**
- Só imagens próprias ou licenciadas, colocadas na pasta `apoio`.

**Qualidade técnica**
- MP4 1080×1920, H.264 High yuv420p, AAC 48 kHz estéreo.
- Cadência da gravação preservada; rotação do celular aplicada.
- Voz normalizada a −14 LUFS.
- Margens para os botões das redes: topo 230 px, base 420 px, direita 150 px.
- Zoom limitado a 1,5× de ampliação, para manter a nitidez.

## 3. Tecnologia

**Linguagem e dependências**
- Python 3.10 a 3.14; testado em 3.12 e 3.14, inclusive no Windows do usuário.
- Bibliotecas: faster-whisper (transcrição local), numpy, Pillow, OpenCV (headless), tkinter (janelas).
- FFmpeg e ffprobe para decodificar, montar e codificar.

**Transcrição**
- Feita localmente em pt-BR, com tempo de cada palavra.
- Modelo `medium` para uso real e `small` para testes.
- Roda em CPU (int8), com uso de placa de vídeo quando disponível.

**Composição**
- O vídeo é montado quadro a quadro com numpy e Pillow, em camadas.
- O FFmpeg recebe os quadros por pipe e codifica o MP4.

**Instalação no Windows**
- `instalar.bat` cria o ambiente `.venv`, instala as dependências, baixa o FFmpeg e o modelo de
  transcrição, e cria um atalho na área de trabalho.

## 4. Fluxo de trabalho

1. **Preparar:** sonda o vídeo (rotação, cadência), monta uma folha com quadros de contato,
   detecta o rosto e transcreve uma única vez. A transcrição fica salva e é reaproveitada.
2. **Corrigir a transcrição:** troca palavras mantendo os tempos ("e tu" → "IPTU") e junta
   frases partidas por engano.
3. **Plano JSON por versão:** trechos escolhidos (frases inteiras F01, F02...) na ordem final,
   modelo, variante, narrativa, textos em tela e o momento em que cada um aparece.
4. **Montagem:**
   - extração com número exato de quadros e de amostras de áudio;
   - corte automático de pausas;
   - normalização de volume em duas passagens;
   - todos os tempos de legenda e de elementos são recalculados depois dos cortes.
5. **Composição e codificação** do MP4.
6. **Verificação automática:**
   - ffprobe, decodificação completa e contagem de quadros;
   - volume (LUFS) e pico;
   - sincronia por correlação de áudio em cada corte (desvio medido: ≤ 0,7 ms);
   - na amostra de teste, leitura de um código de quadro (nenhum quadro fora do lugar);
   - comparação de "mesmo trecho" entre versões;
   - folha de quadros nos cortes e nos letreiros, para inspeção visual.
7. **Relatório** `relatorio.md` com arquivo, duração e trechos usados de cada versão.

## 5. Formatos disponíveis (12)

| Formato | Descrição | Variantes |
|---|---|---|
| Fala direta | Você falando, letreiro inicial, aproximações nos pontos de ênfase | — |
| **Dinâmico (estilo viral)** | Pacote de retenção completo (ver seção 6) | — |
| Lo-fi | Simples, só corte de pausas e legenda discreta | curto, integral |
| Caixinha de pergunta | Pergunta em cartão e você respondendo | — |
| Tela dividida | Rosto + painel (checklist, texto, comparação, gráfico de barras), com paginação automática para manter a letra legível | rosto em cima, rosto embaixo |
| Tela duplicada | Dois enquadramentos seus ao mesmo tempo | plano aberto em cima, close em cima |
| B-roll sem fala | Imagens da pasta apoio + texto + "Leia a descrição"; sem imagens, lista as cenas a gravar | apoio, cartões gráficos |
| Audiograma | Foto + onda de áudio + legenda | foto no topo, foto ao lado, vídeo com onda |
| Linha do tempo | Datas (só se ditas) ou etapas em sequência | fala em cima, fala embaixo, círculo, tela cheia |
| Lousa | Palavras-chave escritas à mão, com setas | clara, quadro-negro (rosto em círculo), caderno |
| Miniaula visual | Cartões explicativos em tela cheia entre as falas | — |
| Carrossel | Imagens estáticas 1080×1350 numeradas (não é vídeo) | — |

**Narrativas**
- Abre com a pergunta ou a frase central.
- Resposta primeiro.
- Ordem original da fala.

**Modos para vários formatos da mesma gravação**
- "Mesmo trecho": muda só a apresentação.
- "Montagens diferentes": cada formato pode usar trechos e ordem diferentes.

**Ajustes reutilizáveis**
- `ajustes.json`: tamanho de letra, cores, posições e ritmo, por modelo.
- `perfil.json`: identidade visual, nome/cargo e vocabulário que melhora a transcrição.

## 6. Pacote "Dinâmico" (técnicas de retenção já implementadas)

| Técnica | O que faz |
|---|---|
| Gancho | Título de atenção nos 3 s iniciais, em caixa amarela, inclinado e com animação, posicionado acima da cabeça. |
| Legenda dinâmica | 1 a 3 palavras por vez, letras grandes com contorno, palavra falada destacada e maior, com animação de entrada. Palavras-chave em outra cor: números, negativas, condições, siglas e vocabulário do perfil. |
| Zoom ritmado | Aproximação alternada a cada corte (disfarça o "pulo"), aproximação lenta contínua e zoom maior na troca de trecho, sempre ≤ 1,5×. |
| Transições | Flash branco curto e som de "whoosh" nas trocas de trecho. |
| Números falados | Números de 2 ou mais dígitos aparecem num cartão animado, com contagem; anos só aparecem. |
| Ícones animados | Desenhados pelo próprio código: check, X, alerta, documento, calendário, dinheiro, igreja. O alerta é automático em "atenção", "cuidado" e "importante". |
| Imagens da pasta apoio | Tela dividida (imagem em cima, você embaixo) ou tela cheia; foto horizontal sobre fundo desfocado. Sem plano, entra quando a palavra do nome do arquivo é dita. |
| Barra de progresso | No topo do vídeo. |
| Nome e cargo | Faixa entre 3 e 7 s, se preenchidos no perfil. |
| Realce de cor | Curva leve de contraste e calor aplicada só ao vídeo. |
| Som | Efeitos sintetizados no código (sem direitos de terceiros) e música de fundo opcional (`apoio/trilha.*`), que abaixa automaticamente sob a voz. |
| "Turbinar" | Aplica zoom ritmado, barra, flash, realce e sons aos outros formatos, sem mudar o layout. |

## 7. Formas de uso

1. **Aplicativo com janelas** (`Editor de Videos.bat` ou atalho na área de trabalho):
   1. escolher o vídeo (é copiado para `entrada`);
   2. transcrever;
   3. corrigir palavras ("trocar X por Y");
   4. marcar os formatos e as variantes, a ordem da explicação, "mesmo trecho", "turbinar",
      efeitos sonoros e música;
   5. clicar em Gerar;
   6. abrir a pasta dos vídeos prontos e o relatório.

   Há dois modos:
   - **Automático:** o código escolhe os trechos e os textos sozinho.
   - **Claude Code:** o pedido é enviado ao Claude Code instalado (`claude -p`) ou copiado para
     o usuário colar nele.
2. **Claude Code direto na pasta:** escrever "Edite a gravação" ou pedidos como "lo-fi, caixinha
   e tela dividida com o mesmo trecho", "refaça só a tela dividida com letras maiores",
   "estilo viral".
3. **Linha de comando:** `editor.bat formatos | entrada | preparar | corrigir | pedido | rascunho |
   renderizar | previa | verificar | ajustar | relatorio | editar`.

## 8. O que foi testado

**Ambiente Linux na nuvem, com amostra sintética**
- A amostra tem voz robótica, um apresentador desenhado e a faixa "AMOSTRA DE TESTE".
- Todos os formatos e variantes foram gerados e passaram nas verificações automáticas.
- Retomada parcial testada: só a versão pedida foi refeita, e as demais ficaram idênticas
  (conferido por soma de verificação md5).
- O modo automático gerou os 14 formatos/variantes do teste sem erro.
- O aplicativo foi testado numa tela virtual: corrigir palavra, gerar e verificar.

**Windows do usuário (Python 3.14)**
- `instalar.bat` e o teste de aceite (lo-fi, caixinha e tela dividida com o mesmo trecho)
  passaram: OK, −14,2 LUFS, sincronia de 0,7 ms, nenhum quadro fora do lugar.

## 9. Limitações conhecidas

- **Rosto:** o detector (OpenCV, Haar) ainda não foi testado com rosto real; na amostra
  desenhada usou-se o centro padrão. O rosto é tratado como fixo, sem rastreamento quadro a
  quadro, e gancho, números e ícones são posicionados em relação a essa estimativa.
- **Modo automático:** é heurístico. Pode escolher trechos longos (cerca de 75 s) e textos de
  lousa e painel menos precisos. Para publicar, recomenda-se o modo Claude Code ou revisão manual.
- **Não testados no Windows:** o aplicativo com janelas e o atalho foram testados no Linux; o
  modo "Claude Code" pelo aplicativo (`claude -p`) não foi testado em lugar nenhum.
- **Desempenho:** a renderização é em CPU, cerca de 2 minutos para 1 minuto de vídeo no
  Dinâmico. Não há aceleração por placa de vídeo na composição.
- **Recursos ausentes:**
  - emojis coloridos;
  - remoção de fundo ou chroma key;
  - banco de imagens ou música da internet (fica de fora por causa das licenças);
  - legendas em arquivo `.srt` separado;
  - exportação em formatos não verticais;
  - publicação automática;
  - análise de desempenho dos vídeos.

## 10. Estrutura de pastas

```
editor/            código (cli, app, fluxo, transcricao, plano, montagem, compositor,
                   modelos, dinamico, broll, carrossel, render, verificar, rascunho, catalogo, estilo)
entrada/           vídeos originais
apoio/             imagens próprias/licenciadas e trilha.* (opcional)
saida/<vídeo>/     transcrição, planos, videos/, verificacao/, relatorio.md
amostras/          amostra de teste + planos de referência
fontes/            Inter e Caveat (licença OFL)
CLAUDE.md          regras editoriais e fluxo para o Claude Code
perfil.json        identidade visual, marca e vocabulário
ajustes.json       ajustes salvos por modelo (criado quando necessário)
```

## 11. Perguntas sugeridas para a revisão externa

1. Que outras técnicas de edição de vídeos curtos aumentam a retenção e ainda não estão na
   lista da seção 6?
2. Que novos formatos ou layouts fazem sentido para conteúdo jurídico e educativo (direito
   para igrejas)?
3. Como melhorar o modo automático (escolha de trechos e de ganchos) sem depender de API paga?
4. Que verificações de qualidade ou de fidelidade jurídica poderiam ser acrescentadas?
5. Que recursos de produtividade ajudariam: fila de vídeos, modelos salvos, legendas `.srt`,
   título e descrição para a postagem, capa (thumbnail)?
