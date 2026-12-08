# Modo canvas — especificação

Evolução do `--video`: em vez de trocar telas (slides), o vídeo navega com uma câmera por um
mundo fixo (um canvas "infinito") montado a partir de texto, sincronizado com a narração.

Decisões tomadas na sessão de grill de 2026-12-05.

## Problema e premissas

- Explicar estruturas (arquitetura, fluxos, mapas de ideias) num vídeo que **navega** pela
  informação, em vez de trocar slides.
- Autor principal: o **Claude** (via skill `/speak`); o usuário revisa. Por isso: layout
  automático, ids em vez de coordenadas e uma prévia obrigatória antes da síntese.
- A cena trafega como **texto** e é montada no lado que renderiza (servidor no `--host`). Não
  há upload de diagramas prontos (o upload reduz para `upload_max_side` e mataria o zoom).
  Imagens continuam só para prints de interface.

## Modo por documento

- Sem cerca ```` ```canvas ````: modo slide atual, sem nenhuma mudança.
- Com cerca ```` ```canvas ````: o documento **inteiro** vive no canvas; toda mudança visual é
  câmera. O corte de slide é uma viagem `~0`.
- **Uma** cerca ```` ```canvas ```` por documento; duas geram erro antes da síntese.
- A cerca é muda no áudio. *(implementação)* O mundo fica na tela desde o início do vídeo,
  em `@all`, onde quer que a cerca esteja (o documento inteiro vive no canvas).

## Cena

- Subconjunto do **flowchart do Mermaid** dentro de ```` ```canvas [resolver] ```` (o padrão
  é `flowchart`; também detectado pela primeira linha). Construção não reconhecida gera aviso.
- `subgraph` = **área** (pode ser aninhada). `id[...]` = card. `-->|rótulo|` = aresta.
  `LR`/`TB` = direção do layout.
- Sem posição manual na v1: o layout é sempre automático.

### Resolvers

- Contrato **na saída**: `Diagram{svg, anchors: {id: bbox}, edges: {(a,b): pontos}}`. O resto
  (câmera, timeline, vídeo) só enxerga isso. Registro simples por nome em
  `tts_md/visual/canvas/`.
- Por dentro, o resolver de flowchart separa `parser → layout → desenho`; o desenho (card, área,
  aresta, tema) é reaproveitável por resolvers futuros.

### Card (v1)

Visual do tema claro das referências do card-maker (`docs/card-maker/imgs/`): fundo
~`#f5f6f8`, card branco, borda fina, cantos arredondados, sem sombra, acento azul-petróleo.
Slots internos fixos; largura fixa (`video.canvas.card_width`), altura cresce com o texto.

| Prop | Mermaid |
| --- | --- |
| `eyebrow` | `api@{ eyebrow: "V2 · PROD_ICV_DB" }` — mono, caixa alta, espaçado |
| `title` + `description` | ``api["`**Título**↵corpo`"]`` — 1ª linha título; no texto só `` `chip` `` e `**negrito**` |
| `badge` | `api@{ badge: "manual" }` — tom inferido (`manual`→warning, `automático`→success, resto→neutral) |
| `image` | `login@{ img: "tela.png" }` |
| `tone` | `api:::warning` — só os 5 tons (`neutral/info/success/warning/danger`) |

- O card nunca corta texto; acima de ~12 linhas sai aviso.
- Paleta trocável (`video.canvas.palette`, formato da spec do card-maker: `bg`, `surface`,
  `border`, `text`, `muted`, `accent` + tons). O escuro estilo shadcn vira paleta alternativa.
- Fontes via `fc-match` em três papéis: sans de título, sans de corpo, mono (chip/eyebrow).
- Código dentro de card: fora (código mora na trilha).

### Trilha automática

- Imagens e blocos de código soltos na narração viram **quadros do tamanho da tela** numa
  área `trilha`, uma fileira abaixo do diagrama, na ordem do texto.
- `![[x.png]]` = câmera vai ao quadro (padrão `~0`; `![[x.png|~1s]]` voa). Grupos lado a lado,
  `!{L3-4}` e `!{120,340}` em px da imagem continuam valendo.
- Ids automáticos: nome do arquivo, `code1`, `code2`…
- *(implementação)* Grupo = imagens na **mesma linha** do texto (não o `group_gap`, que
  depende do áudio): a trilha precisa existir antes da síntese, para a prévia.
- *(implementação)* Cada quadro ocupa **metade** do tamanho em px no mundo (960×540 em 1080p),
  para não esmagar o diagrama no `@all`; enquadrado, o raster aparece 1:1.

## Endereçamento e tags

| Tag | Efeito |
| --- | --- |
| `!{@front}` | Enquadra a área |
| `!{@front/auth}` | Sub-área |
| `!{@front:120,40}` | Ponto em unidades locais (canto superior esquerdo da área) |
| `!{@front:50%,25%}` | Ponto em % da área |
| `!{@front:50%,50% x2}` | Zoom; 1× = a área cabe inteira na tela |
| `!{@api}` | Id solto: vale se único; ambíguo é erro pedindo o caminho |
| `!{@web,db}` | Enquadra vários |
| `!{@all}` | Mundo inteiro |
| `!{@api ~2s}` / `~0` | Força o tempo da viagem; `~0` = corte seco, sem aviso |
| `!{api@50%,30%}` / `!{front:120,40}` | Ponteiro |
| `!{*api}` / `!{*api\|3s}` | Destaque: borda `accent` e o resto esmaecido |

- Coordenada sem área: relativa ao **foco atual** (último alvo da câmera). Com foco em `@all`
  sai aviso.
- `!{clear}` = volta para `@all`. Heading não mexe na câmera.

## Tempo da câmera

- A câmera **chega na âncora**: começa em `âncora − viagem`. O `lead` não se aplica à câmera.
- Viagem pela distância (estilo `d3.interpolateZoom`, easing cúbico), limitada a 0,6–2,0 s.
- Área segura: o card selecionado (alvo da câmera ou destaque) fica a pelo menos `safe_margin`
  (fração da tela, 0,06) de cada borda; a câmera só desliza, nunca muda o zoom. Destaque num card
  fora da área segura gera um movimento até ele. Eixo em que o card é maior que a área segura
  (zoom `xN` proposital) não é ajustado.
- Um movimento nunca começa antes do anterior terminar; sem tempo, comprime até 0,3 s; abaixo
  disso corta seco, com aviso.
- Canvas e primeira tag na mesma linha: a viagem usa o tempo do `lead` disponível.

## Escopo da v1

- Entra: câmera, ponteiro, destaque, cards (props acima), trilha, prévia.
- v2: fluxo `!{web->api->db}` (pulso nas arestas; o contrato já entrega os caminhos).
- Fora: revelação progressiva (contradiz o mundo fixo); posição manual.

## Implementação

- Render: SVG rasterizado com **`resvg-py`** (extra `[video]`); medido ~29 ms/quadro vazio,
  ~106 ms com 60 cards. Pillow segue para ponteiro, legendas e montagem.
- Descarte: um elemento entra no quadro se o **bbox inteiro** intersecta o `viewBox × 1,1`
  (nada some pela metade nem "popa").
- Pool de processos só para quadros de transição; trechos parados continuam um quadro só
  (VFR, como hoje). Transição a 60 fps (`video.canvas.motion_fps`; medido: +~30 ms por quadro extra, só nos trechos em movimento).
- Layout: **Graphviz `dot -Tjson`** (clusters nativos, curvas das arestas). Só posiciona; o
  desenho é nosso. Tamanho dos cards medido antes e passado como fixo.
- Prévia: `tts-md doc.md --canvas-preview` → `output/<nome>.canvas.png`, sem áudio. Mostra o
  mundo em `@all` com os ids e os enquadramentos de câmera numerados (`--canvas-plain` desliga; *implementação:* uma flag à parte, porque um valor
  opcional engoliria o arquivo em `--canvas-preview doc.md`).
  Stdout: árvore de áreas e tags que não resolvem; código ≠ 0 se houver erro. Os mesmos erros
  param o `--video` antes da síntese.
- Testes: `pytest` (extra `dev`) só na lógica pura do canvas; testes de layout pulados sem
  Graphviz. Visual validado manualmente (vídeos de etapa vão para o Drive).

## Compatibilidade

- Documento sem canvas: nada muda.
- `/health` ganha `"canvas": true|false`.
- Sem canvas disponível (servidor antigo, sem Graphviz, ou local sem Graphviz): **cai para o
  modo slide** — a cerca vira oculta, tags `@`/`*` são removidas, imagens e códigos soltos
  funcionam como hoje — com aviso. Só `--canvas-preview` aborta.
- O cliente passa a coletar refs de imagem também na cerca ```` ```canvas ```` para upload.

## Adoção

- Template do `/speak`: canvas quando há estrutura espacial/relacional ("se eu desenharia
  setas"); slide para conteúdo sequencial; nunca canvas com menos de ~4 cards. Fluxo
  obrigatório: cena → `--canvas-preview` → corrigir → sintetizar.
- README `### Modo canvas`, `examples/canvas.md`, bloco `video.canvas:` no
  `config.example.yaml`.

## Decidir depois

- O contrato do resolver aceitar imagem raster (o card-maker como resolver futuro).
- Arestas entre a cena e a trilha.
