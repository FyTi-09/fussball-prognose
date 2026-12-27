from datetime import timedelta
from prognose import freigabe

def test_block_stat_und_leer():
    assert freigabe.block_stat([])["n"]==0
    z=[(freigabe.START+timedelta(days=7*i),1.) for i in range(20)]
    x=freigabe.block_stat(z)
    assert x["wochen"]==20 and x["untergrenze"]==1.
    assert all(v["status"]=="nicht_freigegeben" for v in freigabe.bericht([]).values())
