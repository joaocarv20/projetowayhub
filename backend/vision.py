"""Visão computacional do WayHub: mede o produto em cm usando uma folha A4 como escala e estima o peso."""
import cv2
import numpy as np

from rules import RuleError

A4_MM = (210, 297)
MAX_CANVAS_PX = 4000

# Calibração do peso: densidade média (g/cm³) por palavra-chave da descrição. Único lugar para ajustar.
DENSITIES = {
    "livro": 0.8, "roupa": 0.15, "eletr": 0.35, "caixa vazia": 0.03,
    "brinquedo": 0.12, "ferrament": 1.0, "alimento": 0.6,
}
DEFAULT_DENSITY = 0.25


def decode(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if img is None:
        raise RuleError("O arquivo enviado não é uma imagem válida.")
    return img


def _order(pts):
    """Cantos na ordem: topo-esq, topo-dir, base-dir, base-esq (pela posição na imagem)."""
    pts = np.asarray(pts, np.float32).reshape(4, 2)
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], np.float32)


def _a4_corners(img):
    gray = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    total = img.shape[0] * img.shape[1]
    for c in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(c)
        if area < 0.01 * total:
            break
        if area > 0.85 * total:  # a própria imagem inteira, não uma folha
            continue
        inside = np.zeros(gray.shape, np.uint8)
        cv2.drawContours(inside, [c], -1, 255, -1)
        if cv2.mean(gray, inside)[0] < 150:  # papel é claro
            continue
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        q = _order(approx)
        w = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
        h = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
        if 1.414 * 0.85 <= max(w, h) / max(min(w, h), 1) <= 1.414 * 1.15:
            return q, w, h
    raise RuleError("Não encontrei a folha A4 na foto. Deixe-a inteira e visível ao lado do produto.")


def _rectify(img):
    """Endireita o plano da A4 (1 px = 1/scale mm). Devolve (imagem, máscara válida, máscara da A4, px por mm)."""
    q, w, h = _a4_corners(img)
    mm_w, mm_h = A4_MM if h > w else A4_MM[::-1]
    scale = float(((w / mm_w) + (h / mm_h)) / 2)
    ih, iw = img.shape[:2]
    # ponytail: perspectiva extrema estoura o canvas; limitamos o tamanho e perdemos resolução
    for _ in range(8):
        dst = np.array([[0, 0], [mm_w * scale, 0], [mm_w * scale, mm_h * scale], [0, mm_h * scale]], np.float32)
        H = cv2.getPerspectiveTransform(q, dst)
        corners = cv2.perspectiveTransform(np.array([[[0, 0], [iw, 0], [iw, ih], [0, ih]]], np.float32), H)[0]
        lo, hi = corners.min(axis=0), corners.max(axis=0)
        if (hi - lo).max() <= MAX_CANVAS_PX:
            break
        scale *= 0.7
    else:
        raise RuleError("A foto está muito inclinada. Tire de frente para o produto e a folha A4.")
    T = np.array([[1, 0, -lo[0]], [0, 1, -lo[1]], [0, 0, 1]], np.float64)
    H2 = T @ H
    size = (int(np.ceil(hi[0] - lo[0])), int(np.ceil(hi[1] - lo[1])))
    rect = cv2.warpPerspective(img, H2, size)
    valid = cv2.warpPerspective(np.full((ih, iw), 255, np.uint8), H2, size)
    a4 = np.zeros(rect.shape[:2], np.uint8)
    cv2.fillConvexPoly(a4, (dst - lo).astype(np.int32), 255)
    return rect, valid, a4, scale


def _product_contour(img):
    rect, valid, a4, scale = _rectify(img)
    k = max(3, int(scale * 4)) | 1  # ~4 mm de margem em volta da A4 e das bordas
    off = cv2.dilate(a4, np.ones((k, k), np.uint8))
    usable = cv2.erode(valid, np.ones((k, k), np.uint8)) & ~off
    if not usable.any():
        raise RuleError("Não encontrei o produto na foto.")
    bg = np.median(rect[usable > 0], axis=0)
    diff = np.linalg.norm(rect.astype(np.float32) - bg, axis=2)
    mask = ((diff > 40) & (usable > 0)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise RuleError("Não encontrei o produto na foto.")
    c = max(contours, key=cv2.contourArea)
    if cv2.contourArea(c) < 400 * scale * scale:  # menos de 4 cm²
        raise RuleError("Não encontrei o produto na foto.")
    return c, scale


def measure_top(img):
    """Foto de cima: (comprimento_cm, largura_cm), comprimento >= largura."""
    # ponytail: o topo do produto fica acima do plano da A4 e aparece um pouco maior (paralaxe);
    # o erro cresce com a altura. Melhoria: corrigir usando a altura da foto de lado.
    c, scale = _product_contour(img)
    (_, _), (a, b), _ = cv2.minAreaRect(c)
    length, width = sorted((a, b), reverse=True)
    return round(float(length) / scale / 10, 1), round(float(width) / scale / 10, 1)


def measure_side(img):
    """Foto de lado: (altura_cm, largura_horizontal_cm)."""
    c, scale = _product_contour(img)
    _, _, w, h = cv2.boundingRect(c)
    return round(float(h) / scale / 10, 1), round(float(w) / scale / 10, 1)


def estimate_weight_kg(volume_cm3, description):
    text = (description or "").lower()
    density = next((d for k, d in DENSITIES.items() if k in text), DEFAULT_DENSITY)
    return round(max(volume_cm3 * density / 1000, 0.01), 2)
