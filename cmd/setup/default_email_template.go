package setup

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"

	"github.com/zitadel/zitadel/backend/v3/instrumentation/logging"
	"github.com/zitadel/zitadel/internal/api/authz"
	"github.com/zitadel/zitadel/internal/command"
	"github.com/zitadel/zitadel/internal/domain"
	"github.com/zitadel/zitadel/internal/eventstore"
	"github.com/zitadel/zitadel/internal/repository/instance"
)

// previousDefaultEmailTemplateSHA256 is the SHA-256 of the default email template
// instances were created with before it hid the action button of notifications without a link.
const previousDefaultEmailTemplateSHA256 = "c26db1e46b686a8066403ae7a4e9f7802656124204f5e11188c9b34084d3173f"

type defaultMailTemplateChanger interface {
	ChangeDefaultMailTemplate(ctx context.Context, policy *domain.MailTemplate) (*domain.MailTemplate, error)
}

// ReplaceDefaultEmailTemplate gives instances that still store the previous default
// email template the current default (DefaultInstance.EmailTemplate), because the
// default is otherwise only used when an instance is created.
// Any other stored template is left untouched.
// The step has no number so that it cannot collide with a numbered step added upstream.
type ReplaceDefaultEmailTemplate struct {
	eventstore *eventstore.Eventstore
	commands   defaultMailTemplateChanger
	template   []byte
	previous   string
}

func (mig *ReplaceDefaultEmailTemplate) Execute(ctx context.Context, _ eventstore.Event) error {
	instances, err := mig.eventstore.InstanceIDs(
		ctx,
		eventstore.NewSearchQueryBuilder(eventstore.ColumnsInstanceIDs).
			OrderDesc().
			AddQuery().
			AggregateTypes(instance.AggregateType).
			EventTypes(instance.InstanceAddedEventType).
			Builder().ExcludeAggregateIDs().
			AggregateTypes(instance.AggregateType).
			EventTypes(instance.InstanceRemovedEventType).
			Builder(),
	)
	if err != nil {
		return fmt.Errorf("%s get instance IDs: %w", mig, err)
	}

	ctx = authz.SetCtxData(ctx, authz.CtxData{UserID: "SETUP"})
	for _, instanceID := range instances {
		ctx := authz.WithInstanceID(ctx, instanceID)
		stored := command.NewInstanceMailTemplateWriteModel(ctx)
		if err := mig.eventstore.FilterToQueryReducer(ctx, stored); err != nil {
			return fmt.Errorf("%s read email template of instance %s: %w", mig, instanceID, err)
		}
		if stored.State != domain.PolicyStateActive || !mig.isPreviousDefault(stored.Template) {
			continue
		}
		logging.Info(ctx, "replace default email template", "instance", instanceID, "migration", mig)
		if _, err := mig.commands.ChangeDefaultMailTemplate(ctx, &domain.MailTemplate{Template: mig.template}); err != nil {
			return fmt.Errorf("%s replace email template of instance %s: %w", mig, instanceID, err)
		}
	}
	return nil
}

func (mig *ReplaceDefaultEmailTemplate) isPreviousDefault(stored []byte) bool {
	sum := sha256.Sum256(stored)
	// A hash match alone is not enough: if the stored template already equals the configured
	// default, ChangeDefaultMailTemplate refuses with NotChanged and setup would stop.
	return hex.EncodeToString(sum[:]) == mig.previous && !bytes.Equal(stored, mig.template)
}

func (mig *ReplaceDefaultEmailTemplate) String() string {
	return "replace_default_email_template"
}
