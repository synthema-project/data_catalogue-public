from sqlmodel import create_engine, SQLModel, Session
from config import settings
from models import NodeDatasetInfo
from sqlalchemy.exc import ProgrammingError
from sqlalchemy import text

#postgres_arg = "postgres:password_prova@localhost:5432/dataset_catalogue"
#postgres_url = f"postgresql://{postgres_arg}"

postgres_arg = f"{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}"
postgres_url = f"postgresql+psycopg2://{postgres_arg}"

connect_args = {}
# Replace pooled connections closed by PostgreSQL or an idle network timeout.
engine = create_engine(
    postgres_url, echo=True, connect_args=connect_args, pool_pre_ping=True
)

def create_db_and_tables():
    #SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)

def add_new_metadata_columns():
    with engine.connect() as connection:
        try:
            connection.execute(text("""
                DO $$
                BEGIN
                    -- Add use_case column
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'data_catalogue'
                        AND column_name = 'use_case'
                    ) THEN
                        ALTER TABLE data_catalogue
                        ADD COLUMN use_case VARCHAR(255);
                    END IF;

                    -- Add timestamp column
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'data_catalogue'
                        AND column_name = 'timestamp'
                    ) THEN
                        ALTER TABLE data_catalogue
                        ADD COLUMN timestamp TIMESTAMP;
                    END IF;

                    -- Add num_records column
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'data_catalogue'
                        AND column_name = 'num_records'
                    ) THEN
                        ALTER TABLE data_catalogue
                        ADD COLUMN num_records INTEGER;
                    END IF;

                    -- Add num_features column
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'data_catalogue'
                        AND column_name = 'num_features'
                    ) THEN
                        ALTER TABLE data_catalogue
                        ADD COLUMN num_features INTEGER;
                    END IF;

                    -- Add schema column
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'data_catalogue'
                        AND column_name = 'data_schema'
                    ) THEN
                        ALTER TABLE data_catalogue
                        ADD COLUMN data_schema JSONB;
                    END IF;

                    -- Add dataset_metadata column
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'data_catalogue'
                        AND column_name = 'dataset_metadata'
                    ) THEN
                        ALTER TABLE data_catalogue
                        ADD COLUMN dataset_metadata JSON;
                    END IF;

                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'data_catalogue'
                        AND column_name = 'dataset_role'
                    ) THEN
                        ALTER TABLE data_catalogue ADD COLUMN dataset_role VARCHAR(32);
                    END IF;

                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'data_catalogue'
                        AND column_name = 'dataset_meta'
                    ) THEN
                        ALTER TABLE data_catalogue ADD COLUMN dataset_meta JSON;
                    END IF;

                    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'synthetic_data_pools')
                    AND NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'synthetic_data_pools' AND column_name = 'validation_metrics') THEN
                        ALTER TABLE synthetic_data_pools ADD COLUMN validation_metrics JSON DEFAULT '{}'::json;
                    END IF;
                END $$;
            """))

            connection.commit()
            print("Columns added successfully!")

        except ProgrammingError as e:
            connection.rollback()
            print(f"SQL error while adding columns: {e}")

        except Exception as e:
            connection.rollback()
            print(f"Unexpected error: {e}")

'''
def add_use_case_column():
    with engine.connect() as connection:
        try:
            # Esegui la query per aggiungere la colonna `use_case`
            connection.execute(text("""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1
                        FROM information_schema.columns
                        WHERE table_name = 'nodedatasetinfo' AND column_name = 'use_case'
                    ) THEN
                        ALTER TABLE nodedatasetinfo ADD COLUMN use_case VARCHAR(255);
                    END IF;
                END $$;
            """))
            connection.commit()
            print("Colonna 'use_case' aggiunta con successo!")
        except ProgrammingError as e:
            connection.rollback()
            print(f"Errore durante l'aggiunta della colonna: {e}")
        except Exception as e:
            connection.rollback()
            print(f"Errore inatteso: {e}")
'''

def add_datasets_column_to_usecases():
    """
    Safely adds the 'datasets' TEXT[] column to the 'usecases' table
    if it does not already exist.
    """
    with engine.connect() as connection:
        try:
            connection.execute(text("""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1
                        FROM information_schema.columns
                        WHERE table_name = 'usecases'
                        AND column_name = 'datasets'
                    ) THEN
                        ALTER TABLE usecases
                        ADD COLUMN datasets TEXT[] DEFAULT '{}'::text[] NOT NULL;
                    END IF;
                END $$;
            """))
            connection.commit()
            print("Column 'datasets' successfully added to 'usecases' table!")

        except ProgrammingError as e:
            connection.rollback()
            print(f"ProgrammingError while adding column: {e}")

        except Exception as e:
            connection.rollback()
            print(f"Unexpected error: {e}")

def migrate_usecase_datasets_to_jsonb():
    with engine.connect() as conn:
        try:
            # 1. Drop existing default (ARRAY default incompatible)
            conn.execute(text("""
                ALTER TABLE usecases
                ALTER COLUMN datasets DROP DEFAULT;
            """))

            # 2. Convert the column type to JSONB
            conn.execute(text("""
                ALTER TABLE usecases
                ALTER COLUMN datasets TYPE JSONB
                USING to_jsonb(datasets);
            """))

            # 3. Add a JSONB default
            conn.execute(text("""
                ALTER TABLE usecases
                ALTER COLUMN datasets
                SET DEFAULT '{}'::jsonb;
            """))

            conn.commit()
            print("Migration completed successfully!")

        except Exception as e:
            conn.rollback()
            print("Migration failed:", e)
            raise

def migrate_schema_and_metadata_columns():
    """
    Renames legacy columns:
      schema   -> data_schema
      metadata -> dataset_metadata
    """
    with engine.connect() as connection:
        try:
            connection.execute(text("""
                DO $$
                BEGIN
                    -- Rename schema -> data_schema
                    IF EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name='nodedatasetinfo'
                        AND column_name='schema'
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name='nodedatasetinfo'
                        AND column_name='data_schema'
                    )
                    THEN
                        ALTER TABLE nodedatasetinfo
                        RENAME COLUMN schema TO data_schema;
                    END IF;

                    -- Rename metadata -> dataset_metadata
                    IF EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name='nodedatasetinfo'
                        AND column_name='metadata'
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name='nodedatasetinfo'
                        AND column_name='dataset_metadata'
                    )
                    THEN
                        ALTER TABLE nodedatasetinfo
                        RENAME COLUMN metadata TO dataset_metadata;
                    END IF;
                END $$;
            """))

            connection.commit()
            print("Schema & metadata column migration completed!")

        except Exception as e:
            connection.rollback()
            print("Migration failed:", e)
            raise


def get_session():
    with Session(engine) as session:
        yield session







def migrate_dataset_partitions():
    with engine.begin() as connection:
        for name, kind in [('dataset_role', 'VARCHAR'), ('collection_id', 'VARCHAR'),
                           ('configuration_version', 'VARCHAR'), ('dataset_meta', 'JSON'),
                           ('evaluation_configuration', 'JSON')]:
            connection.execute(text(f"ALTER TABLE data_catalogue ADD COLUMN IF NOT EXISTS {name} {kind}"))
