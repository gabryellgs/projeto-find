#!/usr/bin/env python
"""
Teste de reprodutibilidade do T1 sem local.
Verifica que com seed 42, T1 atinge score médio 0.903 (valor esperado do TCC).
"""
import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'find.settings')
django.setup()

from correspondencia.models import ParGabarito
from items.models import Item
from correspondencia.texto import normalizar, texto_do_item
from correspondencia.estrategias import T1
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def test_t1_sem_local_seed_42():
    """Testa se T1 sem local com seed 42 reproduz score médio 0.903."""

    # Regenerar dados com seed 42
    from django.core.management import call_command
    call_command('gerar_dados', '--semente', '42', verbosity=0)

    # Get all gabarito pairs
    pares = ParGabarito.objects.select_related('perdido', 'achado').all()

    # Get ALL 80 achados (candidatos) - INCLUINDO distratores
    achados = list(Item.objects.filter(
        status__in=['achado', 'confirmado', 'pendente_confirmacao']
    ).exclude(usuario__username='tcc_dono'))

    # Get perdidos
    perdidos = list(Item.objects.filter(status='perdido', usuario__username='tcc_dono'))

    # Create lookup
    gabarito = {p.perdido_id: p.achado_id for p in pares}

    # Initialize T1 WITHOUT local (incluir_local=False)
    t1 = T1(incluir_local=False)
    t1.preparar(achados)

    scores_corretos = []

    for perdido in perdidos:
        scores = t1.pontuar(perdido)
        correto_id = gabarito.get(perdido.id)
        if correto_id is None:
            continue
        score_correto = scores.get(correto_id, 0)
        scores_corretos.append(score_correto)

    score_medio = sum(scores_corretos) / len(scores_corretos)

    # TCC expected value
    VALOR_ESPERADO = 0.903
    TOLERANCIA = 0.001  # 3 casas decimais

    print(f"Score médio T1 (sem local, seed 42): {score_medio:.3f}")
    print(f"Valor esperado (TCC): {VALOR_ESPERADO:.3f}")
    print(f"Diferença: {abs(score_medio - VALOR_ESPERADO):.3f}")

    assert abs(score_medio - VALOR_ESPERADO) < TOLERANCIA, \
        f"T1 score médio {score_medio:.3f} != esperado {VALOR_ESPERADO:.3f}"

    print("✅ TESTE PASSOU: T1 reproduz score médio 0.903 com seed 42")
    return score_medio


def test_t1_com_local_seed_42():
    """Testa se T1 COM local com seed 42 NÃO reproduz 0.903 (deve ser ~0.810)."""

    # Regenerar dados com seed 42
    from django.core.management import call_command
    call_command('gerar_dados', '--semente', '42', verbosity=0)

    # Get all gabarito pairs
    pares = ParGabarito.objects.select_related('perdido', 'achado').all()

    # Get ALL 80 achados (candidatos) - INCLUINDO distratores
    achados = list(Item.objects.filter(
        status__in=['achado', 'confirmado', 'pendente_confirmacao']
    ).exclude(usuario__username='tcc_dono'))

    # Get perdidos
    perdidos = list(Item.objects.filter(status='perdido', usuario__username='tcc_dono'))

    # Create lookup
    gabarito = {p.perdido_id: p.achado_id for p in pares}

    # Initialize T1 WITH local (incluir_local=True - default)
    t1 = T1(incluir_local=True)
    t1.preparar(achados)

    scores_corretos = []

    for perdido in perdidos:
        scores = t1.pontuar(perdido)
        correto_id = gabarito.get(perdido.id)
        if correto_id is None:
            continue
        score_correto = scores.get(correto_id, 0)
        scores_corretos.append(score_correto)

    score_medio = sum(scores_corretos) / len(scores_corretos)

    # With local, should be around 0.810 (not 0.903)
    print(f"Score médio T1 (COM local, seed 42): {score_medio:.3f}")
    print(f"Valor com local é diferente de 0.903: {abs(score_medio - 0.903) > 0.01}")

    assert abs(score_medio - 0.903) > 0.01, \
        f"T1 COM local não deveria dar 0.903, deu {score_medio:.3f}"

    print("✅ TESTE PASSOU: T1 COM local dá valor diferente (~0.810)")
    return score_medio


if __name__ == '__main__':
    print("=" * 60)
    print("TESTE DE REPRODUTIBILIDADE T1 - TCC CORRESPONDÊNCIA")
    print("=" * 60)

    print("\n--- Teste 1: T1 SEM local (deve dar 0.903) ---")
    test_t1_sem_local_seed_42()

    print("\n--- Teste 2: T1 COM local (não deve dar 0.903) ---")
    test_t1_com_local_seed_42()

    print("\n" + "=" * 60)
    print("TODOS OS TESTES PASSARAM ✅")
    print("=" * 60)