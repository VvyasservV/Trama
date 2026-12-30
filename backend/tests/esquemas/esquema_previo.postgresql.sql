-- Esquema que creaba create_all antes de usar migraciones (b08f36f). No cambiar.

CREATE TABLE eventos_webhook (
    webhook_id VARCHAR(128) NOT NULL,
    tipo VARCHAR(64) NOT NULL,
    recibido TIMESTAMP WITH TIME ZONE NOT NULL,
    procesado TIMESTAMP WITH TIME ZONE,
    error TEXT,
    PRIMARY KEY (webhook_id)
);

CREATE TABLE negocios (
    id SERIAL NOT NULL,
    nombre VARCHAR(120) NOT NULL,
    giro VARCHAR(60) NOT NULL,
    correo VARCHAR(254) NOT NULL,
    clave_hash VARCHAR(200) NOT NULL,
    pey_api_key_cifrada TEXT NOT NULL,
    webhook_secreto_cifrado TEXT,
    creado TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (id)
);

CREATE UNIQUE INDEX ix_negocios_correo ON negocios (correo);

CREATE TABLE pedidos (
    id SERIAL NOT NULL,
    negocio_id INTEGER,
    token VARCHAR(64) NOT NULL,
    cliente VARCHAR(120) NOT NULL,
    descripcion TEXT NOT NULL,
    total NUMERIC(12, 2) NOT NULL,
    creado TIMESTAMP WITH TIME ZONE NOT NULL,
    cancelado BOOLEAN NOT NULL,
    demo BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(negocio_id) REFERENCES negocios (id)
);

CREATE INDEX ix_pedidos_negocio_id ON pedidos (negocio_id);

CREATE UNIQUE INDEX ix_pedidos_token ON pedidos (token);

CREATE TABLE avances (
    id SERIAL NOT NULL,
    pedido_id INTEGER NOT NULL,
    fecha TIMESTAMP WITH TIME ZONE NOT NULL,
    tipo VARCHAR(20) NOT NULL,
    texto TEXT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(pedido_id) REFERENCES pedidos (id)
);

CREATE INDEX ix_avances_pedido_id ON avances (pedido_id);

CREATE TABLE etapas (
    id SERIAL NOT NULL,
    pedido_id INTEGER NOT NULL,
    orden INTEGER NOT NULL,
    nombre VARCHAR(80) NOT NULL,
    al_pagar VARCHAR(80) NOT NULL,
    monto NUMERIC(12, 2) NOT NULL,
    pagado NUMERIC(12, 2) NOT NULL,
    estado VARCHAR(20) NOT NULL,
    habilitada TIMESTAMP WITH TIME ZONE,
    liquidada TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id),
    FOREIGN KEY(pedido_id) REFERENCES pedidos (id)
);

CREATE INDEX ix_etapas_pedido_id ON etapas (pedido_id);

CREATE TABLE facturas (
    id SERIAL NOT NULL,
    pedido_id INTEGER NOT NULL,
    uuid VARCHAR(36) NOT NULL,
    serie_folio VARCHAR(60) NOT NULL,
    fecha VARCHAR(25) NOT NULL,
    metodo_pago VARCHAR(3) NOT NULL,
    moneda VARCHAR(3) NOT NULL,
    total NUMERIC(12, 2) NOT NULL,
    emisor_rfc VARCHAR(13) NOT NULL,
    receptor_rfc VARCHAR(13) NOT NULL,
    receptor_nombre VARCHAR(255) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (pedido_id),
    FOREIGN KEY(pedido_id) REFERENCES pedidos (id)
);

CREATE TABLE cobros (
    id SERIAL NOT NULL,
    etapa_id INTEGER NOT NULL,
    metodo VARCHAR(10) NOT NULL,
    pey_id VARCHAR(64) NOT NULL,
    monto NUMERIC(12, 2) NOT NULL,
    estado VARCHAR(20) NOT NULL,
    creado TIMESTAMP WITH TIME ZONE NOT NULL,
    expira TIMESTAMP WITH TIME ZONE NOT NULL,
    pagado TIMESTAMP WITH TIME ZONE,
    qr_string TEXT,
    qr_image TEXT,
    num_ref VARCHAR(7) NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(etapa_id) REFERENCES etapas (id)
);

CREATE INDEX ix_cobros_etapa_id ON cobros (etapa_id);

CREATE UNIQUE INDEX ix_cobros_pey_id ON cobros (pey_id);

CREATE TABLE pagos (
    id SERIAL NOT NULL,
    transaction_id VARCHAR(64) NOT NULL,
    cobro_id INTEGER NOT NULL,
    monto NUMERIC(12, 2) NOT NULL,
    pagado TIMESTAMP WITH TIME ZONE NOT NULL,
    extra BOOLEAN NOT NULL,
    excedente NUMERIC(12, 2) NOT NULL,
    motivo VARCHAR(120),
    devuelto BOOLEAN NOT NULL,
    clabe_cifrada TEXT,
    clabe_ultimos4 VARCHAR(4),
    clave_rastreo VARCHAR(64),
    PRIMARY KEY (id),
    FOREIGN KEY(cobro_id) REFERENCES cobros (id)
);

CREATE INDEX ix_pagos_cobro_id ON pagos (cobro_id);

CREATE UNIQUE INDEX ix_pagos_transaction_id ON pagos (transaction_id);
