"""Linha de comando do editor.  Uso: python -m editor <comando> [opções]

Comandos principais
  formatos                       lista o catálogo de modelos (só os que têm código)
  entrada                        lista os originais em entrada/
  preparar   [-v NOME]           transcreve (uma vez) e extrai quadros para a edição
  corrigir   [-v NOME] --de X --para Y [--frase F09]   corrige a transcrição mantendo tempos
  pedido     "texto"             mostra como um pedido em português é interpretado
  rascunho   [-v NOME] [--pedido "..."]   cria planos de montagem iniciais em planos/
  renderizar [-v NOME] [--versoes a,b]    renderiza (só as versões pedidas) sem sobrescrever entregas
  previa     [-v NOME] [--versoes a,b] [--segundos 4] [--em 10]
  verificar  [-v NOME] [--versoes a,b]    ffprobe, decodificação completa, quadros, volume, sincronia
  ajustar    MODELO chave=valor ...       salva ajustes reutilizáveis (fonte, cor, posição, ritmo)
  relatorio  [-v NOME]                    lista curta das versões entregues
  pacote     [-v NOME] [--versoes 01] [--capa-em 12.5] [--candidatas]  pasta de postagem (MP4, capa, título, descrição, SRT)
  editar     [-v NOME] [--pedido "..."]   fluxo automático completo (rascunho → render → verificação)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .util import (configurar_console, identificar_video, listar_videos, pasta_saida, ler_json,
                   gravar_json, ErroEditor, caminho_livre)


def _video(args) -> Path:
    return identificar_video(getattr(args, "video", None))


def _planos_selecionados(pasta: Path, versoes: str | None) -> list[Path]:
    todos = sorted((pasta / "planos").glob("*.json"))
    if not versoes:
        return todos
    sel = []
    for v in [x.strip() for x in versoes.split(",") if x.strip()]:
        achou = [p for p in todos if p.stem == v] or [p for p in todos if v.lower() in p.stem.lower()]
        if not achou:
            raise ErroEditor(f"Versão '{v}' não encontrada. Planos: {', '.join(p.stem for p in todos)}")
        sel += [a for a in achou if a not in sel]
    return sel


def cmd_formatos(args):
    from .catalogo import listar
    print(listar())


def cmd_entrada(args):
    vs = listar_videos()
    print("Originais em entrada:" if vs else "A pasta entrada está vazia.")
    for v in vs:
        print("  -", v.name)


def cmd_preparar(args):
    from .render import preparar
    v = _video(args)
    p = preparar(v, args.modelo_whisper, args.forcar)
    i = p["info"]
    print(f"Original: {v.name} — {i.largura}×{i.altura} (rotação {i.rotacao}°), {i.duracao:.1f}s, "
          f"{i.fps_float:.3f} fps{' (VFR)' if i.vfr else ''}, áudio: {i.codec_audio}")
    print(f"Rosto: {p['analise']['rosto_original']}")
    print(f"Transcrição: {p['pasta'] / 'transcricao.txt'}")
    print(f"Quadros: {p['pasta'] / p['analise']['folha_contato']}")


def cmd_corrigir(args):
    from .transcricao import corrigir, gravar_txt, juntar_frases
    v = _video(args)
    pasta = pasta_saida(v)
    t = ler_json(pasta / "transcricao.json")
    if not t:
        raise ErroEditor("Rode 'preparar' antes.")
    correcoes = []
    if args.arquivo:
        correcoes = ler_json(Path(args.arquivo))
    elif args.de:
        correcoes = [{"de": args.de, "para": args.para, **({"frase": args.frase} if args.frase else {})}]
    if correcoes:
        t, log = corrigir(t, correcoes)
        print("\n".join(log))
    if args.juntar:
        t = juntar_frases(t, [x.strip() for x in args.juntar.split(",")])
        print("Frases unidas:", args.juntar)
    gravar_json(pasta / "transcricao.json", t)
    gravar_txt(t, pasta / "transcricao.txt")


def cmd_pedido(args):
    from .catalogo import interpretar
    print(json.dumps(interpretar(args.texto), ensure_ascii=False, indent=2))


def cmd_rascunho(args):
    from .catalogo import interpretar
    from .rascunho import planos, sugerir_modelos, classificar
    v = _video(args)
    pasta = pasta_saida(v)
    t = ler_json(pasta / "transcricao.json")
    if not t:
        raise ErroEditor("Rode 'preparar' antes.")
    if args.pedido:
        r = interpretar(args.pedido)
        pedidos = [{"modelo": m["modelo"], "variante": m["variante"]} for m in r["modelos"]]
        if not pedidos:
            raise ErroEditor("Não reconheci nenhum formato no pedido. Use 'formatos'.")
        modo, narr = r["modo"], r["narrativa"]
    else:
        pedidos = sugerir_modelos(classificar(t))
        modo, narr = "montagens_diferentes", None
    criados = []
    for p in planos(t, pedidos, modo, narr):
        destino = caminho_livre(pasta / "planos" / f"{p['versao']}.json")
        p["versao"] = destino.stem
        gravar_json(destino, p)
        criados.append(destino)
    print("Planos criados (revise antes de renderizar):")
    for c in criados:
        print("  -", c)


def cmd_renderizar(args, previa=None):
    from .render import preparar, renderizar
    from . import relatorio
    v = _video(args)
    prep = preparar(v)
    planos = _planos_selecionados(prep["pasta"], args.versoes)
    if not planos:
        raise ErroEditor("Nenhum plano em planos/. Crie com 'rascunho' ou escreva os planos.")
    feitos = []
    for p in planos:
        plano = ler_json(p)
        plano.setdefault("versao", p.stem)
        r = renderizar(v, plano, prep, previa=previa)
        feitos.append(r)
        alvo = r.get("arquivo") or r.get("pasta") or r.get("status")
        print(f"   ✔ {plano['versao']}: {alvo}")
        if r.get("quadro"):
            print(f"     quadro: {r['quadro']}")
        for a in r.get("avisos", []):
            print(f"     ⚠ {a}")
        if r.get("status") == "sem_imagens":
            print(f"     ⚠ sem imagens de apoio: veja {prep['pasta'] / 'broll_cenas_a_gravar.txt'}")
    if not previa:
        print("Relatório:", relatorio.gravar(prep["pasta"]))
    return feitos


def cmd_previa(args):
    em = args.em if args.em is not None else 0.0
    return cmd_renderizar(args, previa=(em, args.segundos))


def cmd_verificar(args):
    from .verificar import verificar, comparar_mesmo_trecho
    from . import relatorio
    v = _video(args)
    pasta = pasta_saida(v)
    rend = sorted((pasta / "planos" / "renderizados").glob("*.json"))
    if getattr(args, "exatos", None):
        rend = [r for r in rend if r.stem in args.exatos]
    elif args.versoes:
        nomes = [x.strip().lower() for x in args.versoes.split(",")]
        rend = [r for r in rend if any(n in r.stem.lower() for n in nomes)]
    resultado = ler_json(pasta / "verificacao" / "verificacao.json", {}) or {}
    grupos: dict[str, list] = {}
    amostra = "AMOSTRA DE TESTE" in v.name
    for r in rend:
        res = ler_json(r)["resultado"]
        if not res.get("arquivo") or not Path(res["arquivo"]).exists():
            continue
        nome = Path(res["arquivo"]).name
        print(f"Verificando {nome}...")
        rel = verificar(Path(res["arquivo"]), res, v, pasta / "verificacao" / Path(res["arquivo"]).stem, amostra)
        resultado[nome] = rel
        falhas = [k for k, ok in rel["checks"].items() if not ok]
        print(f"   {'✔ OK' if rel['ok'] else '✖ FALHOU: ' + ', '.join(falhas)} — {rel['ffprobe']['dimensoes']}, "
              f"{rel['ffprobe']['duracao']}s, {rel['ffprobe']['codec_video']}/{rel['ffprobe']['codec_audio']} "
              f"{rel['ffprobe']['taxa_audio']} Hz, {rel['volume']['lufs_integrado']} LUFS")
        if rel.get("sincronia_audio"):
            print(f"     sincronia: pior desvio {rel['sincronia_audio']['pior_atraso_ms']} ms em "
                  f"{rel['sincronia_audio']['pecas_com_fala']} trechos")
        if rel.get("codigo_quadro"):
            c = rel["codigo_quadro"]
            print(f"     código de quadro: {c['leituras']} leituras, {c['divergentes']} divergentes")
        if res.get("modo") == "mesmo_trecho":
            grupos.setdefault(json.dumps(res.get("trechos_chave") or [t["inicio_original"] for t in res["trechos"]]),
                              []).append(Path(res["arquivo"]))
    for chave, arqs in grupos.items():
        if len(arqs) > 1:
            comp = comparar_mesmo_trecho(arqs)
            resultado["_mesmo_trecho_" + "+".join(a.stem for a in arqs)] = comp
            print(f"Mesmo trecho ({', '.join(a.name for a in arqs)}): {'✔' if comp['ok'] else '✖'} "
                  f"durações {comp['duracoes']}, correlação {[c['correlacao'] for c in comp['comparacoes']]}")
    gravar_json(pasta / "verificacao" / "verificacao.json", resultado)
    print("Relatório:", relatorio.gravar(pasta))


def cmd_ajustar(args):
    from .catalogo import validar_modelo
    from .estilo import salvar_ajuste
    mod = args.modelo if args.modelo == "geral" else validar_modelo(args.modelo)
    aj = salvar_ajuste(mod, args.atribuicoes)
    print(f"Ajustes salvos para {mod}:", json.dumps(aj.get(mod), ensure_ascii=False))


def cmd_relatorio(args):
    from . import relatorio
    v = _video(args)
    p = relatorio.gravar(pasta_saida(v))
    print(p.read_text(encoding="utf-8"))


def cmd_pacote(args):
    """Pacote de postagem: MP4 + capa + título + descrição + SRT + manifesto, por versão em vídeo."""
    from . import publicar
    v = _video(args)
    pasta = pasta_saida(v)
    disponiveis = publicar.versoes_de_video(pasta)
    if args.versoes:
        pedidas = [x.strip() for x in args.versoes.split(",") if x.strip()]
        alvo = [d for d in disponiveis if any(d == p or d.startswith(p) for p in pedidas)]
        # entre _v2/_v3 da mesma versão, o pedido "03" pega todas; "03_tela_dividida_v3" pega só ela
    else:
        alvo = disponiveis
    if not alvo:
        raise ErroEditor("Nenhuma versão em vídeo para empacotar. Versões disponíveis: "
                         + (", ".join(disponiveis) or "nenhuma"))
    if args.candidatas:
        for versao in alvo:
            d, _ = publicar._renderizado(pasta, versao)
            mp4 = publicar._mp4_da_versao(pasta, versao, d["resultado"])
            cands = publicar.candidatas_capa(v, mp4, d["resultado"])
            minis = publicar.miniaturas(v, mp4, d["resultado"], cands, pasta / ".tmp" / "capas" / versao)
            print(f"{versao}: instantes sugeridos para a capa (do mais nítido):")
            for c, m in zip(cands, minis):
                print(f"   {c['t']:7.2f}s  nitidez {c['nitidez']:8.1f}  {m}")
        return
    if args.capa_em is not None and len(alvo) > 1:
        raise ErroEditor("--capa-em vale para uma versão por vez: indique --versoes.")
    falhas = 0
    for versao in alvo:
        r = publicar.montar_pacote(v, versao, capa_em=args.capa_em, com_titulo_na_capa=not args.capa_sem_titulo)
        for linha in publicar.resumo(r):
            print(linha)
        falhas += not r["ok"]
    if falhas:
        raise ErroEditor(f"{falhas} pacote(s) com verificação falhando (ver manifesto.json).")


def cmd_editar(args):
    from .render import preparar
    v = _video(args)
    preparar(v, args.modelo_whisper)
    pasta = pasta_saida(v)
    if args.pedido or not list((pasta / "planos").glob("*.json")):
        cmd_rascunho(args)
    args.versoes = None
    cmd_renderizar(args)
    cmd_verificar(args)


def main(argv=None):
    configurar_console()
    ap = argparse.ArgumentParser(prog="editor", description="Editor de Reels/Shorts/TikTok",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def com_video(nome, **kw):
        s = sub.add_parser(nome, **kw)
        s.add_argument("-v", "--video", help="nome (ou parte) do original em entrada/, ou caminho")
        return s

    sub.add_parser("formatos", help="lista formatos").set_defaults(f=cmd_formatos)
    sub.add_parser("entrada").set_defaults(f=cmd_entrada)
    s = com_video("preparar")
    s.add_argument("--modelo-whisper", default=None, help="tiny, base, small, medium, large-v3")
    s.add_argument("--forcar", action="store_true", help="transcreve de novo")
    s.set_defaults(f=cmd_preparar)
    s = com_video("corrigir")
    s.add_argument("--de"), s.add_argument("--para"), s.add_argument("--frase")
    s.add_argument("--arquivo", help="JSON com lista de correções")
    s.add_argument("--juntar", help="IDs de frases para unir, ex.: F10,F11")
    s.set_defaults(f=cmd_corrigir)
    s = sub.add_parser("pedido")
    s.add_argument("texto")
    s.set_defaults(f=cmd_pedido)
    s = com_video("rascunho")
    s.add_argument("--pedido")
    s.set_defaults(f=cmd_rascunho)
    s = com_video("renderizar")
    s.add_argument("--versoes")
    s.set_defaults(f=cmd_renderizar)
    s = com_video("previa")
    s.add_argument("--versoes")
    s.add_argument("--segundos", type=float, default=4.0)
    s.add_argument("--em", type=float, default=None, help="início da prévia na saída (s)")
    s.set_defaults(f=cmd_previa)
    s = com_video("verificar")
    s.add_argument("--versoes")
    s.set_defaults(f=cmd_verificar)
    s = sub.add_parser("ajustar")
    s.add_argument("modelo")
    s.add_argument("atribuicoes", nargs="+")
    s.set_defaults(f=cmd_ajustar)
    com_video("relatorio").set_defaults(f=cmd_relatorio)
    s = com_video("pacote", help="prepara a pasta de postagem (MP4, capa, título, descrição, SRT)")
    s.add_argument("--versoes", help="ex.: 01,03_tela_dividida_v2 (sem: todas as versões em vídeo)")
    s.add_argument("--capa-em", type=float, default=None, help="instante da capa no vídeo final (s)")
    s.add_argument("--candidatas", action="store_true", help="só lista/gera miniaturas de capas sugeridas")
    s.add_argument("--capa-sem-titulo", action="store_true", help="capa sem o título por cima")
    s.set_defaults(f=cmd_pacote)
    s = com_video("editar")
    s.add_argument("--pedido")
    s.add_argument("--modelo-whisper", default=None)
    s.set_defaults(f=cmd_editar)
    args = ap.parse_args(argv)
    try:
        args.f(args)
    except ErroEditor as e:
        print(f"\n✖ {e}", file=sys.stderr)
        sys.exit(2)
