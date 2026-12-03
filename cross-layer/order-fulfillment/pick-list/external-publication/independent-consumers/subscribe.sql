-- Slot creation runs on the source before this script. Separate creation also supports
-- two databases in one PostgreSQL cluster. PostgreSQL owns initial copying and progress.
CREATE SUBSCRIPTION :"subscriber" CONNECTION :'source_dsn' PUBLICATION :publications
    WITH (create_slot=false, slot_name=:'subscriber');
