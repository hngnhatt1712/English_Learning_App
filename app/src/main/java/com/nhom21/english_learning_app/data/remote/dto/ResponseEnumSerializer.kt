package com.nhom21.english_learning_app.data.remote.dto

import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerializationException
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder

/**
 * Decodes a response enum so that a value added by a newer server becomes [unknown].
 *
 * The generated enum serializer cannot do this for `val x: E? = null`: `coerceInputValues` replaces an
 * unrecognised value with the property default, so it would become `null`, which already means "no value".
 * The descriptor is a plain string on purpose. Coercion only looks at enum descriptors.
 */
internal abstract class ResponseEnumSerializer<E : Enum<E>>(
    serialName: String,
    entries: List<E>,
    private val unknown: E,
    private val wireName: (E) -> String?,
) : KSerializer<E> {
    private val byWireName: Map<String?, E> = entries.filter { wireName(it) != null }.associateBy(wireName)

    override val descriptor = PrimitiveSerialDescriptor(serialName, PrimitiveKind.STRING)

    override fun deserialize(decoder: Decoder): E = byWireName[decoder.decodeString()] ?: unknown

    /** [unknown] has no wire name, so it can never be sent to the server. */
    override fun serialize(encoder: Encoder, value: E) {
        encoder.encodeString(wireName(value) ?: throw SerializationException("$value has no wire value"))
    }
}
