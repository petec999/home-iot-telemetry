"""Exact, idempotent patch of the household Floor Control bridge."""
MARKER = "VIOMI_NATIVE_PREVIEW_V2"


def apply_patch(source):
    if MARKER in source:
        expected = ("out['v']=2", "self.s.update(h='',z=0,r=1)",
                    "self.publish_preview(floor,a,b,sa)",
                    "require((self.s['a'],self.s['i'],self.s['h'])==expected")
        if source.count(MARKER) != 1 or not all(fragment in source for fragment in expected):
            raise ValueError("Niepełna poprawka podglądu w istniejącym mostku")
        return source

    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError("Nieobsługiwana wersja mostka przy: " + old.strip().splitlines()[0])
        source = source.replace(old, new, 1)

    replace(
        "    if not isinstance(x,dict) or set(x)!={'op','f','id','t'}:return None",
        """    if not isinstance(x,dict):return None
    fields={'op','f','id','t'}
    if x.get('op') in ('confirm','save'):
        fields.update(('i','h'))
        if type(x.get('i')) is not int or not 0<x['i']<=4294967295:return None
        if not isinstance(x.get('h'),str) or not re.fullmatch('[0-9a-f]{64}',x['h']):return None
    if set(x)!=fields:return None""")
    replace("out=dict(s);out['v']=1;", "out=dict(s);out['v']=2;")
    replace("        self.fc,self.m,self.r=fc,m,r",
            """        # VIOMI_NATIVE_PREVIEW_V2
        self.preview=module(BASE/'viomi_native_preview.py','viomi_native_preview')
        self.fc,self.m,self.r=fc,m,r""")
    replace("        m.ssh_transport=lambda _:transport(m,r)",
            "        self.s.update(h='',z=0)\n        m.ssh_transport=lambda _:transport(m,r)")
    replace("    def capture(self):\n        self.stationary()",
            "    def capture(self):\n        self.s.update(h='',z=0,r=1)\n        self.stationary()")
    replace(
        "    def capture(self):",
        """    def publish_preview(self,floor,manifest,files,archive=None):
        try:
            sampled=datetime.fromisoformat(manifest['collected_utc'])
            require(sampled.utcoffset() is not None,'Brak strefy czasowej odczytu')
            digest=self.preview.publish(floor,manifest,files,archive)
            self.s.update(h=digest,z=int(sampled.timestamp()))
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as err:
            self.s['m']='Błąd podglądu natywnego. Sprawdź dziennik mostka.'
            print('Podgląd natywny:',err,flush=True)
    def capture(self):""")
    replace(
        """                    self.s['m']='Mapa rozpoznana; potwierdz obraz i polozenie przed sprzataniem.'
                    return""",
        """                    self.s['m']='Mapa rozpoznana; potwierdź mapę i położenie robota.'
                    self.publish_preview(floor,a,b,sa)
                    return""")
    replace(
        """                prev=self.s['a'];require(prev==f,'Kondygnacja nie jest rozpoznana')
                self.capture()
                require(self.s['a']==f,'Mapa zmienila sie')""",
        """                expected=(f,x['i'],x['h'])
                require((self.s['a'],self.s['i'],self.s['h'])==expected,
                        'Podgląd zmienił się. Odśwież mapę.')
                self.capture()
                require((self.s['a'],self.s['i'],self.s['h'])==expected,
                        'Bieżący odczyt różni się od oglądanej mapy.')""")
    replace(
        "                self.s['m']='Odrębna mapa; zapisz jako pietro tylko po sprawdzeniu obrazu.'",
        """                self.s['m']='Sprawdź, czy natywna mapa kandydata przedstawia piętro.'
                self.publish_preview('candidate',a,b)""")
    replace(
        """                expect=self.candidate
                self.capture()
                require(self.candidate==expect,'Mapa zmienila sie; sprawdz jeszcze raz')""",
        """                expect=self.candidate
                displayed=(x['i'],x['h'])
                require((self.s['i'],self.s['h'])==displayed,'Podgląd kandydata zmienił się.')
                self.capture()
                require(self.candidate==expect and (self.s['i'],self.s['h'])==displayed,
                        'Mapa zmieniła się; sprawdź jeszcze raz')""")
    replace(
        "    assert parse_request(json.dumps({**x,'op':'save','f':'pietro'}),n,'')",
        "    assert parse_request(json.dumps({**x,'op':'save','f':'pietro','i':1,'h':'a'*64}),n,'')")
    replace(
        "self.s['m']='Wlasciwa mapa jest juz w robocie. Potwierdz obraz.'",
        "self.s['m']='Robot ma już mapę tej kondygnacji. Sprawdź mapę i położenie robota.'")
    replace(
        "self.s['r']=0;self.s['m']='Mapa '+f+' potwierdzona.'",
        "self.s['r']=0;self.s['m']='Potwierdzono mapę i położenie robota na tej kondygnacji.'")
    replace(
        "                self.fc.save_floor(self.r,ROOT,'pietro',a,b)\n                self.archives();self.capture();return",
        """                self.fc.save_floor(self.r,ROOT,'pietro',a,b)
                self.archives();self.capture()
                if self.s['a']=='pietro' and self.s['h']:
                    self.s['m']='Zapisano mapę piętra. Sprawdź mapę i położenie robota.'
                return""")
    # Only relevant when the patched copy executes its own installer.
    replace("get('v')==1 and report.get('g')", "get('v')==2 and report.get('g')")
    compile(source, "floor-bridge.py", "exec")
    return source
