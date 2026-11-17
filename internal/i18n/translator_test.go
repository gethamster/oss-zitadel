package i18n

import (
	"fmt"
	"io"
	"testing"

	"github.com/nicksnyder/go-i18n/v2/i18n"
	"github.com/sirupsen/logrus"
	"github.com/sirupsen/logrus/hooks/test"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"golang.org/x/text/language"
)

func TestLocalizeWarningOmitsArguments(t *testing.T) {
	logger := logrus.StandardLogger()
	oldHooks, oldOutput, oldLevel := logger.Hooks, logger.Out, logger.Level
	logger.ReplaceHooks(make(logrus.LevelHooks))
	hook := test.NewGlobal()
	logger.SetOutput(io.Discard)
	logger.SetLevel(logrus.WarnLevel)
	t.Cleanup(func() {
		logger.ReplaceHooks(oldHooks)
		logger.SetOutput(oldOutput)
		logger.SetLevel(oldLevel)
	})

	bundle := i18n.NewBundle(language.English)
	require.NoError(t, bundle.AddMessages(language.English, &i18n.Message{
		ID:    "TemplateFailure",
		Other: "{{range .Code}}{{.}}{{end}}",
	}))
	localizer := i18n.NewLocalizer(bundle, "en")
	const sentinel = "one-time-code-must-not-be-logged"

	for _, id := range []string{"MissingMessage", "TemplateFailure"} {
		t.Run(id, func(t *testing.T) {
			hook.Reset()
			assert.Equal(t, id, localize(localizer, id, map[string]interface{}{"Code": sentinel}))

			entries := hook.AllEntries()
			require.Len(t, entries, 1)
			entry := entries[0]
			assert.Equal(t, logrus.WarnLevel, entry.Level)
			assert.Equal(t, "missing translation", entry.Message)
			assert.Equal(t, id, entry.Data["id"])
			assert.NotContains(t, fmt.Sprint(entry.Data), sentinel)
			output, err := entry.String()
			require.NoError(t, err)
			assert.NotContains(t, output, sentinel)
		})
	}
}
