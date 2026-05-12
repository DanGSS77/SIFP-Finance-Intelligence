import sqlite3
import pandas as pd
from pathlib import Path
from typing import Optional
import yaml

class TransactionDB:
    def __init__(self, db_path: str = "data/sifp_database.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        """Inicializa as tabelas do modelo relacional."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys = ON;")
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                type TEXT,
                owner TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                budget_limit REAL DEFAULT 0.0,
                color TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS transactions (
                id TEXT PRIMARY KEY,
                date TEXT NOT NULL,
                description TEXT NOT NULL,
                amount REAL NOT NULL,
                currency TEXT NOT NULL,
                account_id INTEGER,
                category_id INTEGER,
                raw_type TEXT,
                expense_type TEXT,
                is_anomaly BOOLEAN DEFAULT 0,
                is_planned BOOLEAN DEFAULT 0,
                FOREIGN KEY (account_id) REFERENCES accounts(id),
                FOREIGN KEY (category_id) REFERENCES categories(id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS transaction_tags (
                transaction_id TEXT,
                tag_id INTEGER,
                PRIMARY KEY (transaction_id, tag_id),
                FOREIGN KEY (transaction_id) REFERENCES transactions(id) ON DELETE CASCADE,
                FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
            )
        ''')

        conn.commit()
        conn.close()

    def get_or_create_account(self, name: str, type_val: str, owner: str) -> int:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM accounts WHERE name = ?", (name,))
        row = cursor.fetchone()
        if row:
            acc_id = row[0]
        else:
            cursor.execute("INSERT INTO accounts (name, type, owner) VALUES (?, ?, ?)", (name, type_val, owner))
            acc_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return acc_id

    def get_or_create_category(self, name: str, budget_limit: float = 0.0) -> int:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        # Carregar orçamentos se não foram fornecidos e estiver inserindo
        if budget_limit == 0.0:
            config_path = Path("config/rules.yaml")
            if config_path.exists():
                with open(config_path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f)
                    budget_limits = data.get("budget_limits", {})
                    budget_limit = budget_limits.get(name, 0.0)

        cursor.execute("SELECT id FROM categories WHERE name = ?", (name,))
        row = cursor.fetchone()
        if row:
            cat_id = row[0]
            # Atualiza o limite de orçamento caso ele tenha sido modificado no yaml
            cursor.execute("UPDATE categories SET budget_limit = ? WHERE id = ?", (budget_limit, cat_id))
        else:
            cursor.execute("INSERT INTO categories (name, budget_limit) VALUES (?, ?)", (name, budget_limit))
            cat_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return cat_id

    def get_or_create_tag(self, name: str) -> int:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM tags WHERE name = ?", (name,))
        row = cursor.fetchone()
        if row:
            tag_id = row[0]
        else:
            cursor.execute("INSERT INTO tags (name) VALUES (?)", (name,))
            tag_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return tag_id

    def insert_processed_transactions(self, df: pd.DataFrame) -> int:
        """
        Insere transações pré-processadas no banco de dados normalizado.
        O df deve conter: id, date, description, amount, currency, raw_type, 
        source_file, owner, category, expense_type, is_anomaly.
        """
        if df is None or df.empty:
            return 0

        # Identificar contas
        account_map = {}
        for _, row in df[['source_file', 'owner']].drop_duplicates().iterrows():
            src = str(row['source_file'])
            acc_type = 'credit' if 'cartao' in src.lower() or 'nubank' in src.lower() or 'fatura' in src.lower() else 'checking'
            acc_id = self.get_or_create_account(name=src, type_val=acc_type, owner=str(row['owner']))
            account_map[src] = acc_id

        # Identificar categorias
        category_map = {}
        if 'category' in df.columns:
            for cat in df['category'].unique():
                cat_name = str(cat) if pd.notna(cat) else "Outros"
                cat_id = self.get_or_create_category(cat_name)
                category_map[cat_name] = cat_id

        df_to_insert = df.copy()
        
        # Format dates
        if pd.api.types.is_datetime64_any_dtype(df_to_insert['date']):
            df_to_insert['date'] = df_to_insert['date'].dt.strftime('%Y-%m-%d')
            
        records = df_to_insert.to_dict(orient='records')
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        inserted_count = 0
        for r in records:
            src = str(r.get('source_file', ''))
            acc_id = account_map.get(src)
            cat_name = str(r.get('category', 'Outros'))
            cat_id = category_map.get(cat_name)
            
            # Tratamento para Múltiplas Tags:
            # Vamos extrair tags da descrição ex: #carro #viagem
            desc = str(r.get('description', ''))
            tags_in_desc = [word.strip('#').lower() for word in desc.split() if word.startswith('#')]
            
            try:
                cursor.execute('''
                    INSERT OR IGNORE INTO transactions 
                    (id, date, description, amount, currency, account_id, category_id, raw_type, expense_type, is_anomaly, is_planned)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    r.get('id'), r.get('date'), desc, r.get('amount'), r.get('currency', 'BRL'),
                    acc_id, cat_id, r.get('raw_type', ''), r.get('expense_type', 'VARIÁVEL'), 
                    1 if r.get('is_anomaly') else 0, 0
                ))
                
                if cursor.rowcount > 0:
                    inserted_count += 1
                    # Associar tags apenas se a transação for nova
                    for tag in tags_in_desc:
                        tag_id = self.get_or_create_tag(tag)
                        cursor.execute('INSERT OR IGNORE INTO transaction_tags (transaction_id, tag_id) VALUES (?, ?)', (r.get('id'), tag_id))
                        
            except sqlite3.Error as e:
                print(f"Erro ao inserir {r.get('id')}: {e}")

        conn.commit()
        conn.close()
        return inserted_count

    def get_all_transactions_denormalized(self) -> Optional[pd.DataFrame]:
        """
        Retorna todas as transações, unindo com categorias, contas e tags.
        """
        conn = sqlite3.connect(self.db_path)
        query = '''
            SELECT 
                t.id, t.date, t.description, t.amount, t.currency, t.raw_type,
                t.expense_type, t.is_anomaly, t.is_planned,
                a.name as source_file, a.owner,
                c.name as category, c.budget_limit,
                GROUP_CONCAT(tg.name, ', ') as tags
            FROM transactions t
            LEFT JOIN accounts a ON t.account_id = a.id
            LEFT JOIN categories c ON t.category_id = c.id
            LEFT JOIN transaction_tags tt ON t.id = tt.transaction_id
            LEFT JOIN tags tg ON tt.tag_id = tg.id
            GROUP BY t.id
        '''
        df = pd.read_sql_query(query, conn)
        conn.close()

        if df.empty:
            return None

        df['date'] = pd.to_datetime(df['date'])
        df['is_anomaly'] = df['is_anomaly'].astype(bool)
        df['is_planned'] = df['is_planned'].astype(bool)
        return df

    def clear_database(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM transaction_tags")
        cursor.execute("DELETE FROM transactions")
        cursor.execute("DELETE FROM categories")
        cursor.execute("DELETE FROM accounts")
        cursor.execute("DELETE FROM tags")
        conn.commit()
        conn.close()
