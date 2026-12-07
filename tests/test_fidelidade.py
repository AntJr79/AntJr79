"""Testes de fidelidade dos textos em tela (item 01). Rodar: python -m unittest discover -s tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from editor.fidelidade import afirmacoes_numericas, validar_fidelidade, texto_afirmativo  # noqa: E402
from editor.plano import Peca  # noqa: E402


def transcricao(*textos, dur_palavra=0.4):
    """Transcrição sintética: uma frase por texto, palavras de duração fixa, 0,5 s entre frases."""
    t, frases, palavras = 0.0, [], []
    for i, txt in enumerate(textos, 1):
        ini = t
        for w in txt.split():
            palavras.append({"w": w, "inicio": round(t, 2), "fim": round(t + dur_palavra - 0.05, 2), "prob": 1.0})
            t += dur_palavra
        frases.append({"id": f"F{i:02d}", "inicio": round(ini, 2), "fim": round(t - 0.05, 2), "texto": txt})
        t += 0.5
    return {"frases": frases, "segmentos": [{"palavras": palavras}], "duracao_audio": t}


def pecas_de(transc, ids):
    """Pedaços que cobrem exatamente as frases indicadas (na ordem dada)."""
    out, s = [], 0.0
    por_id = {f["id"]: f for f in transc["frases"]}
    for k, i in enumerate(ids):
        f = por_id[i]
        d = f["fim"] - f["inicio"] + 0.1
        out.append(Peca(f["inicio"] - 0.05, f["fim"] + 0.05, s, s + d, 0, 0, k))
        s += d
    return out


def erros(msgs):
    return [m for m in msgs if m.startswith("ERRO")]


def revisar(msgs):
    return [m for m in msgs if m.startswith("REVISAR")]


class Numeros(unittest.TestCase):
    def test_normalizacao(self):
        self.assertEqual(afirmacoes_numericas("Prazo de trinta dias"), [("30", "dia")])
        self.assertEqual(afirmacoes_numericas("30 dias"), [("30", "dia")])
        self.assertEqual(afirmacoes_numericas("trinta por cento"), [("30", "%")])
        self.assertEqual(afirmacoes_numericas("art. 150"), [("150", "art")])
        self.assertEqual(afirmacoes_numericas("dois mil e vinte e dois"), [("2022", None)])
        self.assertEqual(afirmacoes_numericas("um imóvel da igreja"), [])

    def test_numero_fora_do_corte_falha(self):
        # A diz 10 dias, B diz 30 dias; o corte só tem A → letreiro "30 dias" é ERRO
        t = transcricao("O prazo para recorrer é de dez dias.", "Já para pagar o prazo é de trinta dias.")
        plano = {"elementos": [{"tipo": "letreiro", "texto": "Prazo: 30 dias"}]}
        msgs = validar_fidelidade(plano, t, pecas_de(t, ["F01"]))
        self.assertTrue(erros(msgs), msgs)
        self.assertIn("F02", erros(msgs)[0])   # aponta onde o número realmente aparece

    def test_numero_vinculado_a_outra_frase_falha(self):
        t = transcricao("O prazo para recorrer é de dez dias.", "Já para pagar o prazo é de trinta dias.")
        plano = {"elementos": [{"tipo": "letreiro", "frase": "F01", "texto": "Prazo: 30 dias"}]}
        self.assertTrue(erros(validar_fidelidade(plano, t, pecas_de(t, ["F01", "F02"]))))

    def test_unidade_diferente_falha(self):
        t = transcricao("O prazo é de trinta dias.")
        plano = {"elementos": [{"tipo": "letreiro", "frase": "F01", "texto": "30%"}]}
        msgs = validar_fidelidade(plano, t, pecas_de(t, ["F01"]))
        self.assertTrue(erros(msgs), msgs)

    def test_resumo_fiel_passa(self):
        t = transcricao("O prazo é de trinta dias contados da notificação.")
        plano = {"letreiro_inicial": "Prazo: 30 dias",
                 "elementos": [{"tipo": "letreiro", "frase": "F01", "texto": "30 dias da notificação"}]}
        self.assertEqual(validar_fidelidade(plano, t, pecas_de(t, ["F01"])), [])

    def test_etiqueta_de_pagina_e_apresentacao(self):
        t = transcricao("A igreja precisa guardar os recibos.")
        plano = {"elementos": [{"tipo": "letreiro", "texto": "1/3"},
                               {"tipo": "letreiro", "texto": "2) Guardar os recibos"}]}
        self.assertEqual(erros(validar_fidelidade(plano, t, pecas_de(t, ["F01"]))), [])
        self.assertEqual(texto_afirmativo("pág. 2"), "")

    def test_numero_nunca_dito(self):
        t = transcricao("O prazo é curto.")
        plano = {"elementos": [{"tipo": "letreiro", "frase": "F01", "texto": "Prazo de 5 dias"}]}
        self.assertTrue(erros(validar_fidelidade(plano, t, pecas_de(t, ["F01"]))))


class Negativas(unittest.TestCase):
    def test_negativa_omitida_falha(self):
        t = transcricao("A igreja não paga IPTU sobre o templo.")
        plano = {"elementos": [{"tipo": "letreiro", "frase": "F01", "texto": "Igreja paga IPTU"}]}
        self.assertTrue(erros(validar_fidelidade(plano, t, pecas_de(t, ["F01"]))))

    def test_negativa_omitida_sem_vinculo_falha(self):
        t = transcricao("A igreja não paga IPTU sobre o templo.")
        plano = {"gancho": "Igreja paga IPTU sobre o templo"}
        self.assertTrue(erros(validar_fidelidade(plano, t, pecas_de(t, ["F01"]))))

    def test_negativa_acrescentada_falha(self):
        t = transcricao("A igreja paga a taxa de lixo.")
        plano = {"elementos": [{"tipo": "letreiro", "frase": "F01", "texto": "Não paga taxa de lixo"}]}
        self.assertTrue(erros(validar_fidelidade(plano, t, pecas_de(t, ["F01"]))))

    def test_pergunta_nao_e_afirmacao(self):
        t = transcricao("Igreja paga IPTU?", "Não, a igreja não paga IPTU desde que o imóvel seja usado no culto.")
        plano = {"letreiro_inicial": "Igreja paga IPTU?"}
        self.assertEqual(erros(validar_fidelidade(plano, t, pecas_de(t, ["F01", "F02"]))), [])


class TextoPostagem(unittest.TestCase):
    def test_postagem_conferida_frase_a_frase(self):
        t = transcricao("A igreja não paga IPTU sobre o templo.", "A taxa de lixo é cobrada normalmente.")
        ok = {"texto_postagem": "A igreja não paga IPTU sobre o templo. A taxa de lixo é cobrada."}
        self.assertEqual(erros(validar_fidelidade(ok, t, None)), [])
        ruim = {"texto_postagem": "Boa notícia: a igreja paga IPTU sobre o templo só em 2025."}
        msgs = erros(validar_fidelidade(ruim, t, None))
        self.assertTrue(any("2025" in m for m in msgs), msgs)
        self.assertTrue(any("negativa" in m for m in msgs), msgs)


class Condicoes(unittest.TestCase):
    T = ("A igreja não paga IPTU.",
         "Isso vale para o templo e para a casa pastoral.",
         "Desde que o imóvel seja usado nas atividades da igreja.")
    PLANO = {"elementos": [{"tipo": "letreiro", "frase": "F01", "texto": "Igreja não paga IPTU"}]}

    def test_condicao_empurrada_por_frase_intermediaria_fora_do_corte_falha(self):
        t = transcricao(*self.T)
        msgs = validar_fidelidade(self.PLANO, t, pecas_de(t, ["F01", "F02"]))
        self.assertTrue(erros(msgs), msgs)
        self.assertIn("F03", erros(msgs)[0])

    def test_condicao_no_corte_passa(self):
        t = transcricao(*self.T)
        self.assertEqual(erros(validar_fidelidade(self.PLANO, t, pecas_de(t, ["F01", "F02", "F03"]))), [])

    def test_condicao_antes_vinculada(self):
        t = transcricao("Se o imóvel estiver alugado para terceiros, a regra muda.", "Aí a igreja paga IPTU.")
        plano = {"elementos": [{"tipo": "letreiro", "frase": "F02", "condicoes": ["F01"],
                                "texto": "Igreja paga IPTU"}]}
        self.assertTrue(erros(validar_fidelidade(plano, t, pecas_de(t, ["F02"]))))
        self.assertEqual(erros(validar_fidelidade(plano, t, pecas_de(t, ["F01", "F02"]))), [])

    def test_condicao_antes_na_frase_anterior(self):
        t = transcricao("Desde que o imóvel seja do culto,", "a igreja não paga IPTU.")
        plano = {"elementos": [{"tipo": "letreiro", "frase": "F02", "texto": "Igreja não paga IPTU"}]}
        self.assertTrue(erros(validar_fidelidade(plano, t, pecas_de(t, ["F02"]))))

    def test_ressalva_fraca_vai_para_revisao(self):
        t = transcricao("A igreja não paga IPTU.", "Mas a taxa de lixo continua.")
        msgs = validar_fidelidade(self.PLANO, t, pecas_de(t, ["F01"]))
        self.assertEqual(erros(msgs), [])
        self.assertTrue(revisar(msgs), msgs)

    def test_carrossel_sem_montagem(self):
        t = transcricao(*self.T)
        plano = {"paginas": [{"titulo": "Igreja não paga IPTU", "frase": "F01"}]}
        # sem montagem (carrossel): a condição existe na gravação; não é erro, mas pede conferência
        self.assertEqual(erros(validar_fidelidade(plano, t, None)), [])


if __name__ == "__main__":
    unittest.main()
