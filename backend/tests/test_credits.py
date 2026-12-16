"""Ficha técnica de cada faixa no detalhe do álbum (backend/app/utils/credits.py):
mesma regra da planilha (créditos da obra + próprios + do álbum que indicam a faixa)."""

from __future__ import annotations

from backend.app.utils.credits import attach_track_credits


def _track(position, type_="track", credits=None, work=None):
    return {"position": position, "type_": type_, "credits": credits, "work": work}


def test_credito_do_album_vai_so_para_as_faixas_indicadas():
    tracks = [_track("1"), _track("2"), _track("3"), _track("7")]
    participants = [
        {"name": "Fred Maher", "anv": "", "role": "Producer", "tracks": "1, 7"},
        {"name": "John Keane", "anv": "", "role": "Producer", "tracks": "2 to 3"},
        {"name": "Doug Sax", "anv": "", "role": "Mastered By", "tracks": ""},  # geral: fica só no álbum
    ]
    attach_track_credits(tracks, participants)
    assert [t["credits"] for t in tracks] == [
        [{"name": "Fred Maher", "role": "Producer"}],
        [{"name": "John Keane", "role": "Producer"}],
        [{"name": "John Keane", "role": "Producer"}],
        [{"name": "Fred Maher", "role": "Producer"}],
    ]


def test_lado_inteiro_e_subfaixa_herda_credito_da_obra():
    tracks = [
        _track("A1"),
        _track("", "index", credits=[{"name": "Regente", "anv": "", "role": "Conductor"}]),
        _track("A2.1", work="Suíte"),
        _track("B1"),
    ]
    participants = [{"name": "Orquestra (2)", "anv": "", "role": "Orchestra", "tracks": "A"}]
    attach_track_credits(tracks, participants)
    assert tracks[0]["credits"] == [{"name": "Orquestra", "role": "Orchestra"}]  # sem o "(2)"
    # sub-faixa: crédito da obra + o do lado A (o script conta "A2.1" como lado A)
    assert tracks[2]["credits"] == [{"name": "Regente", "role": "Conductor"},
                                    {"name": "Orquestra", "role": "Orchestra"}]
    assert tracks[3]["credits"] is None


def test_variacao_de_nome_e_sem_duplicar():
    tracks = [_track("1", credits=[{"name": "Gaya E Sua Orquestra", "anv": "Gaya", "role": "Arranged By"}])]
    participants = [{"name": "Gaya E Sua Orquestra", "anv": "Gaya", "role": "Arranged By", "tracks": "1"}]
    attach_track_credits(tracks, participants)
    assert tracks[0]["credits"] == [{"name": "Gaya", "role": "Arranged By"}]
    assert participants[0]["name"] == "Gaya"
