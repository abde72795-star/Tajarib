package com.tajarib.neonslider

import android.content.Context
import android.net.Uri
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.io.InputStream
import java.io.OutputStream
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.CipherInputStream
import javax.crypto.CipherOutputStream
import javax.crypto.KeyGenerator
import javax.crypto.spec.GCMParameterSpec

object PrivateVault {
    private const val ALIAS = "tajarib_private_vault_aes"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"
    private const val IV_SIZE = 12

    private fun key(): java.security.Key {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        store.getKey(ALIAS, null)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(
            ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
        ).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build())
        return generator.generateKey()
    }

    fun directory(context: Context): File =
        File(context.noBackupFilesDir, "private_media_vault").apply { mkdirs() }

    fun encrypt(context: Context, input: InputStream, name: String): File {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val output = File(directory(context), System.currentTimeMillis().toString() + "_" + name.replace(Regex("[^A-Za-z0-9._-]"), "_") + ".locked")
        output.outputStream().buffered().use { raw ->
            raw.write(cipher.iv)
            CipherOutputStream(raw, cipher).use { encrypted -> input.use { it.copyTo(encrypted, 256 * 1024) } }
        }
        return output
    }

    fun decrypt(file: File, destination: File) {
        file.inputStream().buffered().use { raw ->
            val iv = ByteArray(IV_SIZE)
            var offset = 0
            while (offset < iv.size) {
                val count = raw.read(iv, offset, iv.size - offset)
                if (count < 0) throw IllegalStateException("ملف الخزنة تالف")
                offset += count
            }
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
            CipherInputStream(raw, cipher).use { decrypted ->
                destination.outputStream().buffered().use { decrypted.copyTo(it, 256 * 1024) }
            }
        }
    }

    fun remove(file: File) { file.delete() }
    fun destroyKey() {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        if (store.containsAlias(ALIAS)) store.deleteEntry(ALIAS)
    }
}
