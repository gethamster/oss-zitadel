package cmd

import (
	"bytes"
	"strings"
	"testing"

	"github.com/spf13/viper"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"github.com/zitadel/zitadel/internal/crypto"
	"github.com/zitadel/zitadel/internal/domain"
)

func testViper(t *testing.T) *viper.Viper {
	t.Helper()
	v := viper.New()
	v.SetConfigType("yaml")
	return v
}

func loadAndUnmarshalHashConfig(t *testing.T, v *viper.Viper, key string) crypto.HashConfig {
	t.Helper()
	var cfg crypto.HashConfig
	require.NoError(t, v.UnmarshalKey(key, &cfg))
	return cfg
}

func loadBaseDefaultConfig(t *testing.T, v *viper.Viper) {
	t.Helper()
	require.NoError(t, v.ReadConfig(bytes.NewBuffer(defaultConfig)))
}

func TestLoadDefaultConfig_WebKeys(t *testing.T) {
	for _, tt := range []struct {
		name     string
		override string
		keyType  string
		bits     int
		curve    string
	}{
		{name: "default RSA 4096", keyType: "rsa", bits: 4096},
		{name: "operator RSA 3072", override: "DefaultInstance:\n  WebKeys:\n    Config:\n      RSABits: '3072'\n", keyType: "rsa", bits: 3072},
		{name: "operator P384", override: "DefaultInstance:\n  WebKeys:\n    Type: ecdsa\n    Config:\n      EllipticCurve: P384\n", keyType: "ecdsa", bits: 4096, curve: "P384"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			v := testViper(t)
			require.NoError(t, loadDefaultConfigInto(v))
			if tt.override != "" {
				require.NoError(t, v.MergeConfig(strings.NewReader(tt.override)))
			}
			assert.Equal(t, tt.keyType, v.GetString("DefaultInstance.WebKeys.Type"))
			assert.Equal(t, tt.bits, v.GetInt("DefaultInstance.WebKeys.Config.RSABits"))
			assert.Equal(t, "sha256", v.GetString("DefaultInstance.WebKeys.Config.RSAHasher"))
			assert.Equal(t, tt.curve, v.GetString("DefaultInstance.WebKeys.Config.EllipticCurve"))
		})
	}
}

func TestLoadDefaultConfig_AuthNKeySizes(t *testing.T) {
	v := testViper(t)
	require.NoError(t, loadDefaultConfigInto(v))
	for _, name := range []string{"SecretGenerators.MachineKeySize", "SecretGenerators.ApplicationKeySize", "KeyConfig.Size"} {
		t.Run(name, func(t *testing.T) {
			size := v.GetInt("SystemDefaults." + name)
			require.Equal(t, 4096, size)
			// Exercise the same generator used when commands create these credentials.
			private, _, err := domain.NewAuthNKeyPair(size)
			require.NoError(t, err)
			key, err := crypto.BytesToPrivateKey(private)
			require.NoError(t, err)
			assert.Equal(t, 4096, key.N.BitLen())
		})
	}
	require.NoError(t, v.MergeConfig(strings.NewReader("SystemDefaults:\n  SecretGenerators:\n    MachineKeySize: 3072\n    ApplicationKeySize: 2048\n  KeyConfig:\n    Size: 2048\n")))
	assert.Equal(t, 3072, v.GetInt("SystemDefaults.SecretGenerators.MachineKeySize"))
	assert.Equal(t, 2048, v.GetInt("SystemDefaults.SecretGenerators.ApplicationKeySize"))
	assert.Equal(t, 2048, v.GetInt("SystemDefaults.KeyConfig.Size"))
	assert.Equal(t, 4096, v.GetInt("SystemDefaults.KeyConfig.CertificateSize"))
}

func TestLoadDefaultConfig_NonFIPSPasswordHasher(t *testing.T) {
	v := testViper(t)
	require.NoError(t, loadDefaultConfigInto(v))
	cfg := loadAndUnmarshalHashConfig(t, v, "SystemDefaults.PasswordHasher")
	assert.Equal(t, crypto.HashNameBcrypt, cfg.Hasher.Algorithm)
}

func TestLoadDefaultConfig_NonFIPSSecretHasher(t *testing.T) {
	v := testViper(t)
	require.NoError(t, loadDefaultConfigInto(v))
	cfg := loadAndUnmarshalHashConfig(t, v, "SystemDefaults.SecretHasher")
	assert.Equal(t, crypto.HashNameBcrypt, cfg.Hasher.Algorithm)
}

func TestLoadDefaultConfig_FIPSPasswordHasher(t *testing.T) {
	v := testViper(t)
	loadBaseDefaultConfig(t, v)
	require.NoError(t, applyFipsDefaultOverlay(v))
	cfg := loadAndUnmarshalHashConfig(t, v, "SystemDefaults.PasswordHasher")
	assert.Equal(t, crypto.HashNamePBKDF2, cfg.Hasher.Algorithm)
	assert.Equal(t, 290000, v.GetInt("SystemDefaults.PasswordHasher.Hasher.Rounds"))
	assert.Equal(t, "sha256", v.GetString("SystemDefaults.PasswordHasher.Hasher.Hash"))
	assert.Empty(t, cfg.Verifiers)
}

func TestLoadDefaultConfig_FIPSSecretHasher(t *testing.T) {
	v := testViper(t)
	loadBaseDefaultConfig(t, v)
	require.NoError(t, applyFipsDefaultOverlay(v))
	cfg := loadAndUnmarshalHashConfig(t, v, "SystemDefaults.SecretHasher")
	assert.Equal(t, crypto.HashNamePBKDF2, cfg.Hasher.Algorithm)
	assert.Equal(t, 290000, v.GetInt("SystemDefaults.SecretHasher.Hasher.Rounds"))
	assert.Equal(t, "sha256", v.GetString("SystemDefaults.SecretHasher.Hasher.Hash"))
	assert.Empty(t, cfg.Verifiers)
}

func TestLoadDefaultConfig_FIPSVerifierKeysEmpty(t *testing.T) {
	v := testViper(t)
	loadBaseDefaultConfig(t, v)
	require.NoError(t, applyFipsDefaultOverlay(v))
	assert.Empty(t, v.GetStringSlice("SystemDefaults.PasswordHasher.Verifiers"))
	assert.Empty(t, v.GetStringSlice("SystemDefaults.SecretHasher.Verifiers"))
}
