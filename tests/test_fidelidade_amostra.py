"""Mutações sobre os planos da AMOSTRA DE TESTE (voz sintética). Pulado se a amostra não foi transcrita
(rode antes: python -m editor preparar -v AMOSTRA)."""
import copy
import glob
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from editor.plano import montar_linha_tempo, validar  # noqa: E402
from editor.estilo import estilo_para  # noqa: E402

TRANSC = glob.glob(str(RAIZ / "saida" / "AMOSTRA DE TESTE*" / "transcricao.json"))


@unittest.skipUnless(TRANSC, "amostra ainda não transcrita")
class MutacoesAmostra(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = json.loads(Path(TRANSC[0]).read_text(encoding="utf-8"))
        cls.lousa = json.loads((RAIZ / "amostras/planos_teste/12_lousa.json").read_text(encoding="utf-8"))

    def msgs(self, pl):
        e = estilo_para(pl["modelo"], pl.get("estilo"))
        r = dict(e["ritmo"])
        r.update(pl.get("corte_pausas") or {})
        pecas, _ = montar_linha_tempo(pl, self.t, self.t.get("duracao_audio", 100), 30.0, r)
        return [a for a in validar(pl, self.t, pecas, e) if not a.startswith("AVISO")]

    def erro(self, pl):
        return any(a.startswith("ERRO") for a in self.msgs(pl))

    def test_planos_antigos_sem_erro(self):
        for p in sorted((RAIZ / "amostras/planos_teste").glob("*.json")):
            pl = json.loads(p.read_text(encoding="utf-8"))
            if pl["modelo"] in ("carrossel", "broll"):
                continue
            with self.subTest(plano=p.stem):
                self.assertFalse(self.erro(pl), self.msgs(pl))

    def test_condicoes_fora_do_corte(self):
        m = copy.deepcopy(self.lousa)
        m["trechos"] = [{"frases": ["F03"]}]
        m["elementos"] = [x for x in m["elementos"] if x["frase"] == "F03"]
        self.assertTrue(self.erro(m))

    def test_negativa_omitida(self):
        m = copy.deepcopy(self.lousa)
        m["elementos"][1]["texto"] = "Paga IPTU"
        self.assertTrue(self.erro(m))

    def test_numero_de_frase_fora_do_corte(self):
        m = copy.deepcopy(self.lousa)
        m["elementos"].append({"tipo": "lousa_caixa", "frase": "F06", "texto": "EC 116/2022"})
        self.assertTrue(self.erro(m))
        m["trechos"].append({"frases": ["F09"]})
        m["elementos"][-1]["frase"] = "F09"
        self.assertFalse(self.erro(m))
        m["elementos"][-1]["texto"] = "116%"
        self.assertTrue(self.erro(m))


if __name__ == "__main__":
    unittest.main()
