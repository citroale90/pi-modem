import json
import sqlite3
import time
from domain import DEFAULTS, contact, settings, number


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA busy_timeout=3000')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS contacts (number TEXT PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, number TEXT, direction TEXT NOT NULL,
          started REAL NOT NULL, connected REAL, ended REAL, outcome TEXT);
        CREATE INDEX IF NOT EXISTS calls_started ON calls(started DESC);
        CREATE TABLE IF NOT EXISTS quality (call_id TEXT PRIMARY KEY, cause TEXT, summary TEXT);
        CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value REAL NOT NULL);
        ''')
        if 'favorite' not in {row[1] for row in self.db.execute('PRAGMA table_info(contacts)')}:
            self.db.execute('ALTER TABLE contacts ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0')
        self.db.execute('PRAGMA user_version=2')
        self.db.execute("INSERT OR IGNORE INTO quality SELECT id,'restart',NULL FROM calls WHERE ended IS NULL")
        self.db.execute("UPDATE calls SET ended=?, outcome='interrupted' WHERE ended IS NULL", (time.time(),))
        self.db.commit()

    def preferences(self):
        row = self.db.execute('SELECT value FROM settings WHERE id=1').fetchone()
        return settings(json.loads(row[0])) if row else dict(DEFAULTS)

    def save_preferences(self, data):
        value = settings(data, self.preferences())
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO settings VALUES (1,?)', (json.dumps(value),))
        return value

    def contacts(self):
        return [dict(row, favorite=bool(row['favorite'])) for row in self.db.execute('SELECT * FROM contacts ORDER BY favorite DESC, name COLLATE NOCASE LIMIT 5000')]

    def save_contact(self, data):
        name, number = contact(data)
        favorite = data.get('favorite', False)
        if type(favorite) is not bool:
            raise ValueError('Preferito non valido')
        old = data.get('old_number')
        if old is not None:
            from domain import number as normalize
            old = normalize(old)
        with self.db:
            if old and not self.db.execute('SELECT 1 FROM contacts WHERE number=?',(old,)).fetchone():
                raise ValueError('Il contatto da modificare non esiste più')
            if old and old != number and self.db.execute('SELECT 1 FROM contacts WHERE number=?',(number,)).fetchone():
                raise ValueError('Questo numero appartiene già a un contatto')
            if old and old != number:
                self.db.execute('DELETE FROM contacts WHERE number=?',(old,))
            if not self.db.execute('SELECT 1 FROM contacts WHERE number=?',(number,)).fetchone() and self.db.execute('SELECT COUNT(*) FROM contacts').fetchone()[0]>=5000:
                raise ValueError('La rubrica contiene già 5000 contatti')
            self.db.execute('INSERT OR REPLACE INTO contacts (number,name,favorite) VALUES (?,?,?)', (number, name, int(favorite)))
        return {'name': name, 'number': number, 'favorite': favorite}

    def delete_contact(self, data):
        destination=number(data.get('number'))
        with self.db:
            self.db.execute('DELETE FROM contacts WHERE number=?',(destination,))
        return {'deleted':True}

    def import_contacts(self, data):
        entries=data.get('contacts')
        if not isinstance(entries,list) or not 1 <= len(entries) <= 5000:
            raise ValueError('Il file deve contenere da 1 a 5000 contatti')
        valid={}
        for entry in entries:
            name,destination=contact(entry)
            favorite=entry.get('favorite',False)
            if 'old_number' in entry or type(favorite) is not bool:
                raise ValueError('Contatto nel file non valido')
            if destination in valid:
                raise ValueError('Il file contiene numeri duplicati')
            valid[destination]=(name,int(favorite))
        current={row[0] for row in self.db.execute('SELECT number FROM contacts')}
        if len(current | valid.keys())>5000:
            raise ValueError('La rubrica può contenere al massimo 5000 contatti')
        # Merge new numbers; existing contacts are preserved, never overwritten by import.
        with self.db:
            for destination,(name,favorite) in valid.items():
                self.db.execute('INSERT OR IGNORE INTO contacts (number,name,favorite) VALUES (?,?,?)',(destination,name,favorite))
        return {'imported':len(valid.keys()-current),'skipped':len(valid.keys()&current)}

    def sync_contacts(self, data):
        # A synchronized number is never deleted. Rename only if the previous
        # value is still the exact name last written by this phone.
        items=data.get('contacts')
        if not isinstance(items,list) or not 1<=len(items)<=200:
            raise ValueError('Gruppo di contatti non valido')
        imported=[];updated=[];seen=set()
        with self.db:
            count=self.db.execute('SELECT COUNT(*) FROM contacts').fetchone()[0]
            for item in items:
                if not isinstance(item,dict):raise ValueError('Contatto non valido')
                value=dict(item)
                previous=value.pop('previous',None)
                name,dest=contact(value)
                if dest in seen:raise ValueError('Numero duplicato')
                seen.add(dest)
                if previous is not None:
                    if not isinstance(previous,str) or not previous:raise ValueError('Nome non valido')
                    changed=self.db.execute('UPDATE contacts SET name=? WHERE number=? AND name=? AND name<>?',
                                            (name,dest,previous,name)).rowcount
                    if changed:updated.append(dest)
                else:
                    added=self.db.execute('INSERT OR IGNORE INTO contacts (number,name,favorite) VALUES (?,?,0)',(dest,name)).rowcount
                    if added:
                        count+=1
                        if count>5000:raise ValueError('Limite di 5000 contatti raggiunto')
                        imported.append(dest)
        return dict(imported=imported,updated=updated,skipped=len(items)-len(imported)-len(updated))

    def missed(self):
        row=self.db.execute("SELECT value FROM metadata WHERE key='history_seen'").fetchone()
        return self.db.execute("SELECT COUNT(*) FROM calls WHERE outcome='missed' AND ended>?",(row[0] if row else 0,)).fetchone()[0]

    def read_history(self):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES ('history_seen',?)",(time.time(),))
        return {'read':True}

    def start(self, call):
        with self.db:
            self.db.execute('INSERT INTO calls (id,number,direction,started) VALUES (?,?,?,?)',
                            (call['token'], call['number'], call['direction'], call['started']))

    def connected(self, call):
        with self.db:
            self.db.execute('UPDATE calls SET connected=? WHERE id=?', (call['connected'], call['token']))

    def end(self, call, outcome):
        with self.db:
            metrics=call.get('_quality')
            cause=call.get('_cause')
            if cause or metrics:
                self.db.execute('INSERT OR REPLACE INTO quality VALUES (?,?,?)',
                                (call['token'],cause,json.dumps(metrics) if metrics else None))
                self.db.execute('DELETE FROM quality WHERE call_id NOT IN (SELECT id FROM calls ORDER BY started DESC LIMIT 100)')
            self.db.execute('UPDATE calls SET ended=?, outcome=? WHERE id=?', (time.time(), outcome, call['token']))

    def history(self):
        rows=[dict(row) for row in self.db.execute('''SELECT calls.*, contacts.name, quality.cause, quality.summary,
          CAST(MAX(0,COALESCE(ended,?) - COALESCE(connected,COALESCE(ended,?))) AS INTEGER) AS duration
          FROM calls LEFT JOIN contacts ON calls.number=contacts.number LEFT JOIN quality ON quality.call_id=calls.id ORDER BY started DESC LIMIT 100''', (time.time(), time.time()))]

        for row in rows:
            raw=row.pop('summary')
            if raw:
                try:row['quality']=json.loads(raw)
                except ValueError:pass
        return rows

    def close(self):
        self.db.close()
