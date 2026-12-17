from .check_replay_repair import inspect,LAB,save


def run():
    results={}
    for name in ('automatic','saved','worker'):
        path=next((LAB/'witness-worker').glob('auto_1658021_*/lineup.html')) if name=='worker' else LAB/('witness-'+name+'.html')
        result=inspect(path)
        assert not any(v['duplicates'] or v['blink'] for v in result['roles'].values())
        print(name,result['roles']['6'])
        results[name]=result
    save(LAB/'witness-browser.json',results)


if __name__=='__main__':run()
