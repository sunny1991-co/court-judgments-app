set +e
pip install -q -r requirements.txt 2>/dev/null
python3 -m pipeline.state_legal_catalogue up out; echo "exit=$?"
python3 -c "
import json;d=json.load(open('out/up_legal.json'))
for x in d['documents']: print(x['id'][:20],x['status'],x.get('bytes'),x.get('sha256','')[:16],x.get('error',''))
print('judgments',len(d['judgments']),sum(j.get('status')=='verified_pdf' for j in d['judgments']));print('failures',d['failures'])"
