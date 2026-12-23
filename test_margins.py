import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'find.settings')
django.setup()

from correspondencia.models import ParGabarito
from mainpage.models import Item
from correspondencia.texto import normalizar
from correspondencia.estrategias import B0, T1, F
from mainpage.views import _calcular_match_score
import imagehash
import numpy as np
from PIL import Image
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Get all gabarito pairs
pares = ParGabarito.objects.select_related('perdido', 'achado').all()

# Get ALL 80 achados (candidatos) - INCLUINDO distratores
achados = list(Item.objects.filter(status__in=['achado', 'confirmado', 'pendente_confirmacao']).exclude(usuario__username='tcc_dono'))
print(f'Total candidatos achados (com distratores): {len(achados)}')

# Get perdidos
perdidos = list(Item.objects.filter(status='perdido', usuario__username='tcc_dono'))
print(f'Total perdidos: {len(perdidos)}')

# Create lookup
gabarito = {p.perdido_id: p.achado_id for p in pares}

# Patch texto_do_item to NOT include local
def texto_do_item_sem_local(item):
    return f'{item.titulo} {item.descricao}'

# T1 without local
class T1SemLocal(T1):
    def preparar(self, candidatos):
        super(T1, self).preparar(candidatos)
        self.vetorizador = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5))
        textos = [normalizar(texto_do_item_sem_local(c)) for c in self.candidatos]
        self.matriz = self.vetorizador.fit_transform(textos)

    def pontuar(self, perdido):
        consulta = self.vetorizador.transform([normalizar(texto_do_item_sem_local(perdido))])
        similaridades = cosine_similarity(consulta, self.matriz)[0]
        return {c.id: float(s) for c, s in zip(self.candidatos, similaridades)}

# V class for image comparison
class VSemLocal:
    def preparar(self, candidatos):
        self.candidatos = list(candidatos)
        self.fotos = {}
        for c in self.candidatos:
            if c.imagem and c.image_hash:
                self.fotos[c.id] = (imagehash.hex_to_hash(c.image_hash), self.histograma(c))

    def histograma(self, item):
        with item.imagem.open('rb') as arquivo:
            img = Image.open(arquivo)
            img.load()
            hsv = img.convert('HSV')
            hist = np.array(hsv.histogram(), dtype=np.float32)
        soma = hist.sum()
        if soma > 0:
            hist /= soma
        return hist

    def pontuar(self, perdido):
        if not (perdido.imagem and perdido.image_hash):
            return {c.id: 0.0 for c in self.candidatos}
        hash_p = imagehash.hex_to_hash(perdido.image_hash)
        hist_p = self.histograma(perdido)
        pontuacoes = {}
        for c in self.candidatos:
            if c.id not in self.fotos:
                pontuacoes[c.id] = 0.0
                continue
            hash_c, hist_c = self.fotos[c.id]
            nota_hash = 1 - (hash_p - hash_c) / hash_p.hash.size
            nota_hist = float(np.minimum(hist_p, hist_c).sum())
            pontuacoes[c.id] = 0.5 * nota_hash + 0.5 * nota_hist
        return pontuacoes

# F without local
class FSemLocal:
    def __init__(self, usar_foto=True):
        self.usar_foto = usar_foto
        self.t1 = T1SemLocal()
        self.v = VSemLocal()

    def preparar(self, candidatos):
        self.candidatos = list(candidatos)
        self.t1.preparar(self.candidatos)
        if self.usar_foto:
            self.v.preparar(self.candidatos)

    def partes(self, perdido):
        texto = self.t1.pontuar(perdido)
        imagem = self.v.pontuar(perdido) if self.usar_foto else None
        resultado = {}
        for c in self.candidatos:
            categoria = 1.0 if c.categoria_id == perdido.categoria_id else 0.0
            if imagem is None:
                final = (0.6 * texto[c.id] + 0.1 * categoria) / 0.7
            else:
                final = 0.6 * texto[c.id] + 0.3 * imagem[c.id] + 0.1 * categoria
            resultado[c.id] = {
                'texto': texto[c.id],
                'imagem': imagem[c.id] if imagem is not None else None,
                'categoria': categoria,
                'final': final,
            }
        return resultado

# B0 sem local (usa _calcular_match_score mas sem local no texto)
# O _calcular_match_score usa apenas titulo e descricao, nao local - ja esta correto
# Mas vamos criar uma versao que usa o mesmo codigo

# Initialize strategies
b0 = B0()
b0.preparar(achados)

t1_sem = T1SemLocal()
t1_sem.preparar(achados)

f_sem = FSemLocal(usar_foto=True)
f_sem.preparar(achados)

f_sem_foto = FSemLocal(usar_foto=False)
f_sem_foto.preparar(achados)

# Metrics with EXACT margin definition: M_q = s_q(a*) - max s_q(a) for a != a*
def calcular_metricas(estrategia, nome):
    recall1 = 0
    recall6 = 0
    rr_sum = 0
    scores_corretos = []
    margens = []

    for perdido in perdidos:
        if hasattr(estrategia, 'partes'):
            partes = estrategia.partes(perdido)
            scores = {cid: info['final'] for cid, info in partes.items()}
        elif hasattr(estrategia, 'pontuar'):
            scores = estrategia.pontuar(perdido)
        else:
            # B0
            scores = {c.id: _calcular_match_score(perdido, c) / 100 for c in achados}

        correto_id = gabarito.get(perdido.id)
        if correto_id is None:
            continue

        # Score do correto
        score_correto = scores.get(correto_id, 0)
        scores_corretos.append(score_correto)

        # Margem EXATA: s_q(a*) - max s_q(a) para a != a*
        # Considera TODOS os candidatos (incluindo distratores)
        max_outro = max([s for cid, s in scores.items() if cid != correto_id], default=0)
        margem = score_correto - max_outro
        margens.append(margem)

        # Ranking para recall/MRR
        sorted_candidatos = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        top_ids = [cid for cid, _ in sorted_candidatos]

        if top_ids[0] == correto_id:
            recall1 += 1

        if correto_id in top_ids[:6]:
            recall6 += 1

        try:
            rank = top_ids.index(correto_id) + 1
            rr_sum += 1.0 / rank
        except ValueError:
            pass

    n = len(perdidos)
    margem_media = sum(margens) / len(margens)
    margem_min = min(margens)
    margem_std = (sum((m - margem_media)**2 for m in margens) / len(margens))**0.5

    print(f'\n{nome}:')
    print(f'  Recall@1: {recall1/n:.3f}')
    print(f'  Recall@6: {recall6/n:.3f}')
    print(f'  MRR: {rr_sum/n:.3f}')
    print(f'  Score médio do correto: {sum(scores_corretos)/len(scores_corretos):.3f}')
    print(f'  Margem média: {margem_media:.3f}')
    print(f'  Margem mínima: {margem_min:.3f}')
    print(f'  Margem desvio-padrão: {margem_std:.3f}')

    return {
        'recall1': recall1/n,
        'recall6': recall6/n,
        'mrr': rr_sum/n,
        'score_medio': sum(scores_corretos)/len(scores_corretos),
        'margem_media': margem_media,
        'margem_min': margem_min,
        'margem_std': margem_std
    }

print('=== COM TODOS OS 80 CANDIDATOS (incluindo distratores) ===')
print('=== TEXTO SEM CAMPO LOCAL ===')

resultados = {}
resultados['B0'] = calcular_metricas(b0, 'B0')
resultados['T1'] = calcular_metricas(t1_sem, 'T1 (sem local)')
resultados['F'] = calcular_metricas(f_sem, 'F (sem local)')
resultados['F sem foto'] = calcular_metricas(f_sem_foto, 'F sem foto (sem local)')

print('\n=== RESUMO PARA COMPARAÇÃO COM TCC ===')
esperados = {
    'B0': (0.173, 0.070),
    'T1': (0.159, 0.047),
    'F': (0.235, 0.137),
    'F sem foto': (0.137, 0.040),
}
for nome, (exp_media, exp_min) in esperados.items():
    r = resultados[nome]
    print(f'{nome}: média={r["margem_media"]:.3f} (esperado {exp_media:.3f}), min={r["margem_min"]:.3f} (esperado {exp_min:.3f}), std={r["margem_std"]:.3f}')