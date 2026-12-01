"""Actualizar cuaderno y comprobaciones al diseño de tabla única."""
from pathlib import Path
import json
ROOT = Path(__file__).resolve().parents[1]
p=ROOT/'tests/test_historico_cod51.py'
t=p.read_text(encoding='utf-8').replace('FROM v_hist_cod51_revision_vigente','FROM hist_cod51_revision').replace("== 3\n", "== 1\n")
t=t.replace("    with patch.object(sql, 'ensure_view', fail_view), pytest.raises(ValueError, match='simulado'):\n        sql.sync_frame(engine, bad_rows, [bad_meta], schema=None, emit=lambda _: None)",
'''    def fail_insert(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith('INSERT'):
            raise ValueError('Fallo simulado después del DELETE')
    sa.event.listen(engine, 'before_cursor_execute', fail_insert)
    with pytest.raises(ValueError, match='simulado'):
        sql.sync_frame(engine, bad_rows, [bad_meta], schema=None, emit=lambda _: None)
    sa.event.remove(engine, 'before_cursor_execute', fail_insert)''')
a=t.index('def test_postgres_view_text_casts_match_but_other_changes_do_not():')
b=t.index('def test_postgres_ddl_has_identity_uniqueness_and_no_txt_modification():',a)
t=t[:a]+t[b:]
t=t.replace("assert 'uq_cod51_revision_origen' in ddl", "assert 'uq_cod51_revision_fila' in ddl")
t=t.replace("assert 'WHERE vigente' in ddl", "assert 'hist_cod51_revision_fuentes' not in ddl")
t=t.replace("assert 'CREATE VIEW sbox_sopben.v_hist_cod51_revision_vigente' in ddl", "assert 'CREATE VIEW' not in ddl and ddl.count('CREATE TABLE') == 1")
p.write_text(t,encoding='utf-8')
p=ROOT/'procesos/cod51/cod51_revision_observaciones_excel.ipynb'
n=json.loads(p.read_text(encoding='utf-8'))
for c in n['cells']:
    text=''.join(c.get('source',[]))
    if c['cell_type']=='markdown':
        text=text.replace('sbox_sopben.v_hist_cod51_revision_vigente','sbox_sopben.hist_cod51_revision')
        text=text.replace('Conserva las versiones anteriores y publica', 'Conserva las versiones anteriores localmente y carga')
        text+='\n\n**Diseño vigente: una sola tabla SQL.** Cada archivo/período reemplaza sus registros si cambió; los demás períodos se conservan. No se crean tabla de fuentes ni vista. La primera ejecución migra los objetos anteriores conocidos, con respaldo local previo y sin CASCADE. Power BI consulta directamente `sbox_sopben.hist_cod51_revision`.\n'
    text=text.replace("print('Vista Power BI:',", "print('Tabla Power BI:',")
    c['source']=text.splitlines(keepends=True)
p.write_text(json.dumps(n,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
