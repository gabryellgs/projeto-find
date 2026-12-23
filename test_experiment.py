import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'find.settings')
django.setup()

from correspondencia.models import ParGabarito
from mainpage.models import Item
from correspondencia.estrategias import B0, T1, F
from mainpage.views import _calcular_match_score

# Get all gabarito pairs
pares = ParGabarito.objects.select_related('perdido', 'achado').all()

# Get all achados (candidatos) - INCLUINDO distratores
achados = list(Item.objects.filter(status__in=['achado', 'confirmado', 'pendente_confirmacao']).exclude(usuario__username='tcc_dono'))

# Get perdidos
perdidos = list(Item.objects.filter(status='perdido', usuario__username='tcc_dono'))

# Create lookup
gabarito = {p.perdido_id: p.achado_id for p in pares}

# Initialize strategies WITHOUT local (incluir_local=False) - DEFAULT for experiments
b0 = B0()
b0.preparar(achados)

t1 = T1(incluir_local=False)
t1.preparar(achados)

f = F(usar_foto=True, incluir_local=False)
f.preparar(achados)

f_sem_foto = F(usar_foto=False, incluir_local=False)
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

print('=== EXPERIMENTO COM TODOS OS 80 CANDIDATOS (incluindo distratores) ===')
print('=== TEXTO SEM CAMPO LOCAL (incluir_local=False) ===')

resultados = {}
resultados['B0'] = calcular_metricas(b0, 'B0')
resultados['T1'] = calcular_metricas(t1, 'T1 (sem local)')
resultados['F'] = calcular_metricas(f, 'F (sem local)')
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