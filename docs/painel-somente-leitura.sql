-- Usuário que o painel publicado usa: só lê. Se a senha vazar pelo Streamlit Cloud,
-- ninguém consegue apagar ou alterar o histórico.
-- Rode no SQL Editor do Neon DEPOIS da primeira coleta (as tabelas precisam existir).
-- Troque a senha por uma longa e aleatória; o Neon recusa senhas fracas.

CREATE ROLE painel WITH LOGIN PASSWORD 'troque-por-uma-senha-longa-e-aleatoria';
GRANT CONNECT ON DATABASE neondb TO painel;
GRANT USAGE ON SCHEMA public TO painel;
GRANT SELECT ON precos, meta TO painel;
