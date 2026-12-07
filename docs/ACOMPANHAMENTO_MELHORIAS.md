# Acompanhamento das 15 melhorias

Arquivo único de acompanhamento: o que foi concluído, os testes executados e o próximo item.
Se a sessão for retomada, continue a partir de **Próximo item**.

**Ordem aprovada**: 01 e 12 (autorizados) → depois, se o usuário aprovar: 04, 03, 09, 05, 07, 13, 11, 10, 15, 14, 08, 06, 02.

**Legenda**:
- **Código**: implementado neste repositório.
- **Amostra**: testado com a amostra sintética (voz sintética, rosto desenhado) e com testes automáticos, em Linux.
- **Windows/real**: conferido no PC do usuário com gravação real.

| Nº | Item | Estado | Código | Amostra | Windows/real |
|----|------|--------|--------|---------|--------------|
| 01 | Letreiros validados contra o trecho exibido | concluído | sim | sim | **pendente** |
| 02 | Conferir as saídas de cada execução do Claude | não iniciado | — | — | — |
| 03 | Editar selecionando frases | não iniciado | — | — | — |
| 04 | Revisar palavras duvidosas ouvindo a ocorrência | não iniciado | — | — | — |
| 05 | Tomadas e duração-alvo | não iniciado | — | — | — |
| 06 | Substituir fala por regravação | não iniciado | — | — | — |
| 07 | Peças afetadas por correção | não iniciado | — | — | — |
| 08 | Acompanhar o movimento do rosto | não iniciado | — | — | — |
| 09 | Documento comentado | não iniciado | — | — | — |
| 10 | Dois caminhos | não iniciado | — | — | — |
| 11 | Série em episódios | não iniciado | — | — | — |
| 12 | Pacote para publicação manual | concluído | sim | sim | **pendente** |
| 13 | Pesquisar o acervo pela fala | não iniciado | — | — | — |
| 14 | Fila de gravações com retomada | não iniciado | — | — | — |
| 15 | Comparar duas aberturas e registrar resultados | não iniciado | — | — | — |

## 01 — Fidelidade ao trecho exibido

**O que mudou**

`editor/fidelidade.py` é um módulo novo. Ele é chamado por `plano.validar`, para todos os modelos, inclusive carrossel e B-roll.

- **Suporte de cada texto**
  - Base: as frases vinculadas (`frase`, `frases`, `suporte`) que estão de fato no corte, com ≥ 50% das palavras dentro dos pedaços usados.
  - Sem vínculo: a frase exibida mais parecida.
  - O validador antigo comparava os números com a gravação inteira. Isso foi substituído.
- **Números**
  - Normalização: "trinta dias" = "30 dias"; "por cento" = %; "R$ 13.709"; "dois mil e vinte e dois" = 2022.
  - São conferidos valor, unidade e referente: art., §, lei, EC, súmula, dia, mês, ano, %, R$, salário...
- **Apresentação**: etiquetas de interface ("1/3", "pág. 2", "2) ...") e `"apresentacao": true` não contam como afirmação.
- **ERRO** (bloqueia a renderização, antes da montagem):
  - número fora do trecho exibido, citando onde ele aparece;
  - número nunca dito;
  - unidade diferente da falada;
  - negativa omitida ou acrescentada sobre o mesmo predicado;
  - condição forte logo antes ou até 2 frases depois da conclusão, fora do corte;
  - condição vinculada no plano (`"condicoes": ["F12"]`) fora do corte;
  - condições anunciadas ("existem condições") sem nenhuma delas no corte.
- **REVISAR** (vai para o relatório em "Conferir antes de publicar", citando frase, tempo e texto):
  - ressalva fraca ("mas...") fora do corte;
  - lista de condições só parcialmente no corte;
  - número dito sem a unidade;
  - negativa sem predicado em comum.
- **Texto da postagem** (`texto_postagem`, `descricao`): conferido frase a frase.
- **Cartões de número** (estilo dinâmico): mostram o valor final desde o 1º quadro. A contagem animada só aparece com `"contagem": true`.

**Testes**

- `tests/test_fidelidade.py`: 18 testes sintéticos. Cobrem:
  - 10 dias em A × 30 dias em B, com o corte contendo só A → ERRO, apontando F02;
  - "30 dias" × "30%";
  - negativa omitida (com e sem vínculo) e negativa acrescentada;
  - pergunta que não conta como afirmação;
  - ressalva afastada por uma frase intermediária e fora do corte → ERRO, e OK quando incluída;
  - condição anterior, vinculada e na frase anterior;
  - ressalva fraca → REVISAR;
  - resumo fiel e etiqueta "1/3" → sem erro;
  - texto de postagem.
- `tests/test_fidelidade_amostra.py`: 4 testes sobre a amostra.
  - Planos antigos 01–17 sem erro (teste de leitura de planos antigos).
  - Mutações: condições fora do corte, negativa omitida, "EC 116" ligada à frase errada, "116%".
- Revalidação manual dos 17 planos de amostra: 0 erros. Há 1 REVISAR legítimo: a lousa 12 omite F09.
- Render do `17_dinamico`: cartão "116" com o valor final já no primeiro quadro (quadros conferidos).

**Pendente (Windows/real)**: conferir com uma gravação real se os avisos REVISAR não ficam excessivos.

## 12 — Pacote de postagem

**O que mudou**

`editor/publicar.py` é um módulo novo, usado por:
- o comando `editor.bat pacote -v NOME [--versoes 01] [--capa-em 12.5] [--candidatas] [--capa-sem-titulo]`;
- o botão **Preparar postagem** do aplicativo (ao lado de "Abrir vídeos prontos").

- **Saída**: `saida/<vídeo>/publicar/<versão>/` com:
  - a cópia do MP4;
  - `capa.jpg` e `capa_sem_texto.jpg`;
  - `titulo.txt`, `descricao.txt`, `legendas.srt`;
  - `manifesto.json`.
  - Um novo pacote da mesma versão vira `_v2`; nada é sobrescrito.
- **Capa**
  - Vem do quadro **da gravação original**, no instante correspondente após os cortes, então não tem legendas queimadas.
  - A escolha é pela nitidez (variância do Laplaciano), longe de cortes e flashes.
  - O título é desenhado dentro das margens seguras.
  - B-roll: usa a imagem de apoio mais nítida. Se o usuário escolher um instante, usa o quadro do MP4 sem sobrepor o título.
  - Escolha manual: no aplicativo, miniaturas + "Outro instante (segundos)"; na linha de comando, `--capa-em`.
- **Título**: vem de `titulo_postagem`, `gancho`, `letreiro_inicial`, `titulo`, `pergunta`, `capa.titulo` ou `frase_inicial`, todos já validados. Sem nenhum deles, usa a 1ª frase da montagem.
- **Descrição**: vem de `descricao` ou `texto_postagem` do plano, ambos validados, ou de `postagem_broll.txt`. Sem eles, é a fala literal da montagem.
- **SRT** (UTF-8, até 42 caracteres × 2 linhas)
  - Gerado das palavras ditas, remapeadas pelos pedaços do vídeo final.
  - Se a transcrição foi corrigida depois da renderização (o hash é guardado na renderização), usa as legendas gravadas naquela renderização e avisa.
  - B-roll: sem SRT e `"sem_fala": true`.
- **Verificações no manifesto**:
  - o registro da renderização corresponde ao MP4 (duração);
  - a cópia é idêntica ao MP4 (sha256);
  - a última legenda termina dentro da duração do MP4;
  - o SRT está em UTF-8.
  - Também registra: hashes de todos os arquivos, hash da transcrição (na renderização e atual) e `amostra_sintetica`.

**Testes**

- `tests/test_publicar.py`: 4 testes.
  - O SRT segue a ordem do vídeo e omite a frase cortada.
  - Nenhuma legenda passa do fim nem se sobrepõe.
  - Transcrição corrigida depois → usa as legendas da renderização.
  - UTF-8 e quebra de linha.
- Amostra:
  - `01_lofi`: 19 blocos; o último termina em 47,467 s, com MP4 de 47,499 s; todas as verificações OK.
  - `13_broll`: sem SRT; capa da imagem de apoio mais nítida (teste com 3 imagens de apoio criadas e depois removidas).
- Aplicativo sob Xvfb (Python 3.14):
  - janela "Preparar postagem" → "Sugerir capas" (6 miniaturas da gravação original) → escolha da 3ª → "Criar pacote(s)";
  - resultado `01_lofi_v2` com a capa em 21,9 s (usuário).

**Limitações**
- Substituição por regravação (item 06) ainda não existe. Quando existir, os pedaços precisam registrar o arquivo de origem para o SRT e a capa.
- O cartão de número no estilo dinâmico ficou sobre a boca no rosto desenhado da amostra: a detecção dá um rosto menor que o real. Conferir com gravação real; o item 08 trata o reposicionamento pelo rosto.

**Pendente (Windows/real)**: abrir pelo atalho, gerar um pacote e conferir a capa e o SRT no celular.

## Testes executados (última rodada)

```
python -m unittest discover -s tests      → 26 testes, OK (Linux, Python 3.13)
python ferramentas/autoteste.py            → OK (amostra sintética, Linux): 8 MP4 verificados,
                                             1080×1920 H.264/AAC 48 kHz, −14,2 LUFS, sincronia 0,7 ms,
                                             0 quadros divergentes, mesmo trecho com correlação 1,0
```

## Próximo item

Aguardando a aprovação do usuário para o próximo lote. Sugestão, pela ordem aprovada: **04** (revisar palavras duvidosas ouvindo a ocorrência).
