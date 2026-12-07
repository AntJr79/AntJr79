"""Testes do pacote de postagem (item 12) que não precisam de vídeo."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from editor import publicar  # noqa: E402
from test_fidelidade import transcricao  # noqa: E402


def resultado(transc, ids, gap=0.0):
    """Registro de renderização sintético com pedaços cobrindo as frases indicadas."""
    pecas, s = [], 0.0
    por_id = {f["id"]: f for f in transc["frases"]}
    for k, i in enumerate(ids, 1):
        f = por_id[i]
        d = f["fim"] - f["inicio"] + 0.1
        pecas.append({"orig": [f["inicio"] - 0.05, f["fim"] + 0.05], "saida": [s, s + d], "trecho": k})
        s += d + gap
    return {"pecas": pecas, "duracao": s, "modelo": "lofi",
            "transcricao_sha256": publicar.sha_transcricao(transc)}


class SRT(unittest.TestCase):
    def test_srt_da_montagem_final(self):
        t = transcricao("Igreja paga IPTU?", "Essa frase foi cortada.", "O templo não paga, desde que seja do culto.")
        res = resultado(t, ["F03", "F01"])          # reordenado e sem F02
        blocos, origem, avisos = publicar.blocos_srt(res, t, res["duracao"])
        texto = " ".join(b["texto"] for b in blocos)
        self.assertNotIn("cortada", texto)
        self.assertLess(texto.index("templo"), texto.index("Igreja"))   # ordem do vídeo, não do original
        self.assertTrue(all(b["fim"] <= res["duracao"] for b in blocos))
        self.assertTrue(all(a["fim"] <= b["inicio"] for a, b in zip(blocos, blocos[1:])))
        self.assertEqual(avisos, [])

    def test_corta_no_fim_do_mp4(self):
        t = transcricao("Uma frase qualquer bem comprida para testar.")
        res = resultado(t, ["F01"])
        blocos, _, _ = publicar.blocos_srt(res, t, res["duracao"] - 0.5)
        self.assertLessEqual(blocos[-1]["fim"], res["duracao"] - 0.5)

    def test_transcricao_corrigida_depois_usa_legendas_do_render(self):
        t = transcricao("A igreja paga e tu.")
        res = resultado(t, ["F01"])
        res["legendas"] = [{"inicio": 0.05, "fim": 1.5, "texto": "A igreja paga e tu."}]
        t2 = transcricao("A igreja paga IPTU.")
        blocos, origem, avisos = publicar.blocos_srt(res, t2, res["duracao"])
        self.assertIn("e tu", blocos[0]["texto"])
        self.assertTrue(avisos)

    def test_formato_utf8_e_quebra(self):
        blocos = [{"inicio": 0.0, "fim": 2.25, "texto": "Imunidade não alcança taxas nem contribuições, atenção"}]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.srt"
            publicar.gravar_srt(blocos, p)
            txt = p.read_bytes().decode("utf-8")
        self.assertIn("00:00:00,000 --> 00:00:02,250", txt)
        self.assertIn("não", txt)
        self.assertTrue(all(len(l) <= publicar.SRT_MAX_CAR for l in txt.splitlines()))


if __name__ == "__main__":
    unittest.main()
