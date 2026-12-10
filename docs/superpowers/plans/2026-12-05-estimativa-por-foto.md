# Estimativa de dimensões e peso por foto — Plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** O Centro envia duas fotos (cima e lado, com folha A4) e uma descrição e recebe altura, largura, comprimento e peso estimados, preenchidos no formulário de novo pedido.

**Architecture:** `backend/vision.py` (OpenCV puro) mede o produto em cm usando a A4 como escala; a rota `POST /api/estimate/package` o expõe; o front troca o botão "Foto do volume" por dois campos de foto, descrição e botão "Estimar pela foto".

**Tech Stack:** Python/Flask, OpenCV (`opencv-python-headless`), NumPy, JS puro, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-05-estimativa-por-foto-design.md`

## Global Constraints

- A4 = 210 x 297 mm.
- Erros de leitura usam `rules.RuleError` (a API responde 422 com `{"error": msg}`, já tratado em `app.py:191`).
- Rota só para perfil Centro: `@auth_required("hub")`.
- Resposta: `{height_cm, width_cm, length_cm, weight_kg, estimated: true, warnings: [str]}`.
- Valores sempre editáveis no front e marcados como "estimado". Textos em português.
- Testes rodam com `cd backend && python -m unittest discover tests`.

## Review Focus

- Foto sem A4 (ou A4 cortada) → 422 "não achei a folha A4", nunca um chute.
- Foto sem produto visível (só a A4 e o fundo) → 422.
- Arquivo que não é imagem / campo faltando (`top`, `side`) → 422, não 500.
- Descrição vazia ou sem palavra-chave conhecida → usa densidade padrão, não falha.
- Comprimento da foto de cima muito diferente da largura horizontal da foto de lado → `warnings` não vazio (resposta ainda 200).

---

### Task 1: Medição pela A4 e peso (`vision.py`)

**Files:**
- Create: `backend/vision.py`
- Create: `backend/tests/test_vision.py`
- Modify: `backend/requirements.txt` (adicionar `opencv-python-headless>=4.9` e `numpy>=1.26`)

**Interfaces:**
- Produces:
  - `measure_top(img: np.ndarray) -> tuple[float, float]` — `(length_cm, width_cm)`, length ≥ width.
  - `measure_side(img: np.ndarray) -> tuple[float, float]` — `(height_cm, horizontal_cm)`.
  - `estimate_weight_kg(volume_cm3: float, description: str) -> float`.
  - `DENSITIES: dict[str, float]` (palavra-chave → g/cm³) e `DEFAULT_DENSITY` — único lugar de calibração.
  - `decode(data: bytes) -> np.ndarray` — levanta `RuleError` se não for imagem.
  - Todas as falhas de leitura levantam `rules.RuleError`.

- [ ] **Step 1: Write the failing tests** em `backend/tests/test_vision.py`. Helper `make_photo(box_w_mm, box_h_mm, a4_portrait=True, with_a4=True, with_box=True) -> np.ndarray`: canvas 1200x1600 cinza (120), A4 branca (255) a 3 px/mm à esquerda, caixa colorida `(40,90,200)` à direita no mesmo plano e na mesma escala. Testes:
  - `test_top_measures_box`: caixa 300x200 mm → `measure_top` ≈ `(30.0, 20.0)` com `assertAlmostEqual(..., delta=1.0)`.
  - `test_side_measures_height`: caixa 150 mm larga x 250 mm alta → `measure_side` ≈ `(25.0, 15.0)`, delta 1.0.
  - `test_no_a4_is_refused`: `with_a4=False` → `assertRaises(RuleError)` em ambas.
  - `test_no_box_is_refused`: `with_box=False` → `RuleError`.
  - `test_decode_rejects_garbage`: `decode(b"nao sou imagem")` → `RuleError`.
  - `test_weight_uses_keyword_and_default`: `estimate_weight_kg(1000, "livros")` ≠ `estimate_weight_kg(1000, "coisa xyz")`; o segundo igual a `1000 * DEFAULT_DENSITY / 1000`.

- [ ] **Step 2: Run to verify fail**

Run: `cd backend && python -m unittest tests.test_vision -v`
Expected: FAIL/ERROR (`No module named 'vision'`).

- [ ] **Step 3: Implement `vision.py`** (`pip install -r requirements.txt` antes).
  - `_a4_quad(img)`: tons de cinza → limiar (Otsu) → maior contorno com `approxPolyDP` de 4 vértices e razão de lados ≈ 1,414 (±15%); senão `RuleError("Não encontrei a folha A4 na foto. Deixe-a inteira e visível ao lado do produto.")`. Ordenar os cantos (TL, TR, BR, BL) pela posição na imagem, para a foto manter o "para cima".
  - `_rectify(img)`: homografia dos cantos da A4 para um retângulo em mm (210x297 se o quadrilátero for mais alto que largo, senão 297x210), a 4 px/mm; o canvas de saída deve cobrir a imagem inteira (transformar os 4 cantos da imagem pela homografia para achar os limites) e devolver também a máscara da A4 retificada.
  - `_object_mask(rectified, a4_mask)`: fundo = mediana das cores da borda do canvas retificado; produto = pixels a mais de ~40 de distância do fundo, fora da A4, com abertura morfológica; maior contorno com área mínima razoável, senão `RuleError("Não encontrei o produto na foto.")`.
  - `measure_top` usa `cv2.minAreaRect` do contorno (lados em cm, ordenados); `measure_side` usa `cv2.boundingRect` (altura = `h`, horizontal = `w`).
  - `estimate_weight_kg`: `volume_cm3 * densidade / 1000`, densidade pela primeira palavra-chave de `DENSITIES` contida em `description.lower()` (chaves iniciais: livro, roupa, eletr, caixa vazia, brinquedo, ferrament, alimento), senão `DEFAULT_DENSITY` (0,25 g/cm³). Arredondar a 2 casas, mínimo 0,01.
  - Comentário `# ponytail:` na medição de cima: o topo do produto fica acima do plano da A4 e aparece um pouco maior (paralaxe); erro cresce com a altura; melhoria futura = corrigir com a altura da foto de lado.

- [ ] **Step 4: Run to verify pass**

Run: `cd backend && python -m unittest tests.test_vision -v`
Expected: 6 testes OK.

- [ ] **Step 5: Commit**

```bash
git add backend/vision.py backend/tests/test_vision.py backend/requirements.txt
git commit -m "feat: medir produto pela folha A4 com OpenCV"
```

---

### Task 2: Rota `POST /api/estimate/package`

**Files:**
- Modify: `backend/app.py` (nova rota logo após `predict_transit`, ~linha 300)
- Modify: `backend/tests/test_vision.py` (classe `EstimateRouteTest`)

**Interfaces:**
- Consumes: Task 1 (`decode`, `measure_top`, `measure_side`, `estimate_weight_kg`).
- Produces: `POST /api/estimate/package`, `multipart/form-data` com arquivos `top`, `side` e campo `description`; resposta no formato das Global Constraints.

- [ ] **Step 1: Write the failing tests** em `EstimateRouteTest` (login de Centro no mesmo padrão do `setUp` do teste de fluxo em `test_wayhub.py`; imagens via `make_photo` codificadas com `cv2.imencode(".png", ...)`):
  - `test_estimates_package`: caixa 300x200 mm de cima e 150x250 mm de lado, descrição "livros" → 200, `estimated is True`, `length_cm`≈30, `width_cm`≈20, `height_cm`≈25 (delta 1.5), `weight_kg > 0`.
  - `test_requires_hub`: sem token → 401; token de motorista → 403.
  - `test_missing_side_is_422`: só `top` → 422.
  - `test_non_image_is_422`: `top` com bytes de texto → 422.
  - `test_photo_without_a4_is_422`: `with_a4=False` → 422 com `"A4"` na mensagem.
  - `test_cross_check_warning`: foto de lado com horizontal ≈ 60% do comprimento de cima → 200 e `warnings` não vazio.

- [ ] **Step 2: Run to verify fail**

Run: `cd backend && python -m unittest tests.test_vision.EstimateRouteTest -v`
Expected: FAIL (404).

- [ ] **Step 3: Implement** `estimate_package()` em `app.py` com `@app.post("/api/estimate/package")` e `@auth_required("hub")`: ler `request.files["top"/"side"]` (campo ausente → `RuleError("Envie as duas fotos: de cima e de lado.")`), `import vision` dentro da função (como `predictor`), `decode`, medir, `volume = length*width*height`, `warnings` com texto se `abs(horizontal - length)/length > 0.25`. Reaproveita o `MAX_CONTENT_LENGTH` já configurado (20 MB) para o limite de upload.

- [ ] **Step 4: Run to verify pass**

Run: `cd backend && python -m unittest discover tests`
Expected: todos OK (os 10 antigos + novos).

- [ ] **Step 5: Commit**

```bash
git add backend/app.py backend/tests/test_vision.py
git commit -m "feat: rota de estimativa de dimensoes e peso por foto"
```

---

### Task 3: Tela de novo pedido

**Files:**
- Modify: `frontend/app.js` (`viewHubOrders`, linha ~660 e logo após o `bindSubmit`)
- Modify: `frontend/styles.css` (estilos do bloco de fotos, perto de `.photo-btn`, linha ~336)

**Interfaces:**
- Consumes: `POST /api/estimate/package` (Task 2); helpers existentes `api(path, {method, form})`, `toast`, `icons.camera`.

- [ ] **Step 1: Substituir o `<button id="photo-btn">`** (app.js:660) por um bloco: dois `<input type="file" accept="image/*" capture="environment">` ("Foto de cima" e "Foto de lado", cada um com dica "com uma folha A4 inteira ao lado do produto"), um `<input name="description" placeholder="Descrição breve (ex.: caixa de livros)">` e `<button type="button" id="estimate-btn" class="btn">Estimar pela foto</button>`, mais um `<div id="estimate-note" class="small hidden">` para o aviso. Os inputs de arquivo ficam fora do `FormData` do envio do pedido (usar `form="x"` inexistente ou ler os arquivos pelo id), pois `formData(form)` é enviado como JSON em `/api/hub/orders` e não pode levar arquivos nem `description`.

- [ ] **Step 2: Implementar o clique** em `#estimate-btn`: exigir as duas fotos (senão `toast(..., "error")`), montar `FormData` (`top`, `side`, `description`), chamar `api("/api/estimate/package", { method: "POST", form })`, preencher `height_cm`, `width_cm`, `length_cm`, `weight_kg` do formulário, disparar `form.dispatchEvent(new Event("input"))` para recalcular a taxa, e mostrar em `#estimate-note` "Valores estimados pela foto — confira antes de publicar" mais `warnings`. Desabilitar o botão durante a chamada; erros vão para `toast(e.message, "error")`.

- [ ] **Step 3: Estilos** em `styles.css` reaproveitando `--green-50`, `--line`, `--ink-3`; remover o comentário "(funcionalidade futura)" de `.photo-btn` se a classe deixar de ser usada.

- [ ] **Step 4: Verificar no navegador** (servidor `wayhub` do `.claude/launch.json`): entrar como `hub.anapolis@wayhub.com`, abrir Pedidos, anexar duas fotos de teste (geradas com `make_photo` e salvas em disco), clicar em Estimar e ver os quatro campos preenchidos, a taxa atualizada e o aviso "estimado". Sem fotos → erro em toast. Foto sem A4 → mensagem do servidor em toast.

- [ ] **Step 5: Commit**

```bash
git add frontend/app.js frontend/styles.css
git commit -m "feat: estimar dimensoes e peso por foto na tela de novo pedido"
```

---

## Self-review

- **Cobertura do spec:** medição por A4 (T1), peso por densidade (T1), rota só-Centro e formato de resposta (T2), recusa quando falha a leitura (T1/T2), limite de upload e tipo de arquivo (T1 `decode`, T2 `MAX_CONTENT_LENGTH`), dependências (T1), tela com campos editáveis e marca "estimado" (T3), teste sintético (T1/T2).
- **Consistência de tipos:** `measure_top -> (length, width)`, `measure_side -> (height, horizontal)` usados igual na T2; nomes de campos da resposta iguais aos `name` dos inputs do formulário.
- **Proporção:** plano curto; corpos de função ficam com quem implementa, só algoritmo não óbvio (retificação) está descrito.
