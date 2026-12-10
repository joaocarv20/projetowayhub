# Estimativa de dimensões e peso por foto (visão computacional)

## Intenção
O Centro Logístico, ao publicar um pedido, tira duas fotos do produto (de cima e de lado), cada uma com uma
folha A4 ao lado, e escreve uma descrição curta. O sistema devolve altura, largura, comprimento e peso estimados
e preenche os campos do pedido. Hoje esses campos são digitados à mão e definem a taxa do motorista
(`rules.calculate_fee_cents`), então medida errada = taxa errada.

## Objetivos
- Medir as 3 dimensões em cm a partir das fotos, usando a A4 (210 x 297 mm) como escala.
- Estimar o peso a partir do volume medido e da descrição.
- Preencher o formulário de novo pedido; o Centro confere e edita antes de publicar.

## Não objetivos
- Treinar modelo próprio (não há dataset de fotos com medida e peso).
- Medir peso de verdade: é sempre estimativa, e a tela avisa.
- Funcionar sem a folha A4 ou com foto muito inclinada.

## Anti-objetivo
Chutar quando a leitura falha. Se a A4 ou o produto não forem achados, a API recusa e pede outra foto.

## Abordagens consideradas
- A. Modelo de visão pronto (Claude) via API: cobre qualquer produto, mas exige chave, internet, tem custo e a medida é chute sem escala. Descartada pelo usuário.
- B. Detecção local (YOLO) + tabela de produtos: pesada (PyTorch), limitada às categorias cadastradas. Descartada.
- **C. A4 + OpenCV (escolhida):** dimensões reais pela escala da folha. Altura vem de uma segunda foto, de lado (escolhida entre foto única com altura digitada ou proporcional).

## Design
- **Backend:** `backend/vision.py` (novo) + rota `POST /api/estimate/package` (multipart: `top`, `side`, `description`; só perfil Centro).
- **Algoritmo por foto:** achar o maior quadrilátero claro com proporção ~1:1,414 (a A4), calcular a homografia e retificar
  o plano; segmentar o produto no plano retificado (excluindo a A4); medir a caixa delimitadora mínima em cm.
  - Foto de cima: comprimento (maior lado) e largura.
  - Foto de lado: altura; o maior lado serve só de checagem cruzada com o comprimento (diferença grande = aviso).
- **Peso:** `volume_cm3 x densidade` (g/cm3). A densidade vem de uma tabela pequena de palavras-chave da descrição
  (livro, roupa, eletrônico, caixa vazia etc.), com padrão quando nada casa. Constante calibrável em um só lugar.
- **Resposta:** `{height_cm, width_cm, length_cm, weight_kg, estimated: true, warnings: []}`; erro 422 com mensagem clara se faltar a A4 ou o produto.
- **Frontend:** na tela de novo pedido, campos de duas fotos, descrição e botão "Estimar pela foto"; preenche os campos existentes, marca "estimado" e mantém tudo editável.
- **Dependências:** `opencv-python-headless` e `numpy` em `backend/requirements.txt`.
- **Limite de upload** e tipo de arquivo validados no servidor (tamanho máximo e só imagem).

## Fica para quem construir
Limiares de segmentação, valores da tabela de densidades, textos de erro e aviso, estilo da tela.

## Verificação
Teste automatizado com imagens sintéticas geradas no próprio teste (A4 branca + caixa de tamanho conhecido): mede dentro de uma tolerância e recusa foto sem A4.
