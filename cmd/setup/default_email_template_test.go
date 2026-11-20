package setup

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"github.com/zitadel/zitadel/internal/api/authz"
	"github.com/zitadel/zitadel/internal/domain"
	"github.com/zitadel/zitadel/internal/eventstore"
	"github.com/zitadel/zitadel/internal/eventstore/repository"
	es_repo_mock "github.com/zitadel/zitadel/internal/eventstore/repository/mock"
	"github.com/zitadel/zitadel/internal/repository/instance"
	"github.com/zitadel/zitadel/internal/repository/policy"
)

type changedTemplate struct {
	instanceID string
	template   []byte
}

type recordingTemplateChanger struct {
	changed []changedTemplate
}

func (c *recordingTemplateChanger) ChangeDefaultMailTemplate(ctx context.Context, policy *domain.MailTemplate) (*domain.MailTemplate, error) {
	c.changed = append(c.changed, changedTemplate{authz.GetInstance(ctx).InstanceID(), policy.Template})
	return policy, nil
}

func TestReplaceDefaultEmailTemplate_Execute(t *testing.T) {
	previous := []byte("previous default")
	current := []byte("current default")
	customised := []byte("customised by hand")
	sum := sha256.Sum256(previous)

	stored := func(command eventstore.Command) eventstore.Event {
		data, err := eventstore.EventData(command)
		require.NoError(t, err)
		return &repository.Event{
			Typ:           command.Type(),
			Data:          data,
			AggregateID:   command.Aggregate().ID,
			AggregateType: command.Aggregate().Type,
			InstanceID:    command.Aggregate().InstanceID,
			ResourceOwner: sql.NullString{String: command.Aggregate().ResourceOwner, Valid: true},
		}
	}
	added := func(instanceID string, template []byte) eventstore.Event {
		return stored(instance.NewMailTemplateAddedEvent(context.Background(), &instance.NewAggregate(instanceID).Aggregate, template))
	}
	changed := func(instanceID string, template []byte) eventstore.Event {
		event, err := instance.NewMailTemplateChangedEvent(context.Background(), &instance.NewAggregate(instanceID).Aggregate,
			[]policy.MailTemplateChanges{policy.ChangeTemplate(template)})
		require.NoError(t, err)
		return stored(event)
	}

	tests := []struct {
		name      string
		instances []string
		events    [][]eventstore.Event
		want      []changedTemplate
	}{
		{
			name:      "previous default is replaced",
			instances: []string{"i1"},
			events:    [][]eventstore.Event{{added("i1", previous)}},
			want:      []changedTemplate{{"i1", current}},
		},
		{
			name:      "current default is untouched",
			instances: []string{"i1"},
			events:    [][]eventstore.Event{{added("i1", current)}},
		},
		{
			name:      "customised template is untouched",
			instances: []string{"i1"},
			events:    [][]eventstore.Event{{added("i1", previous), changed("i1", customised)}},
		},
		{
			name:      "instance without a template is untouched",
			instances: []string{"i1"},
			events:    [][]eventstore.Event{{}},
		},
		{
			name:      "second run finds the replaced template and changes nothing",
			instances: []string{"i1"},
			events:    [][]eventstore.Event{{added("i1", previous), changed("i1", current)}},
		},
		{
			name:      "only instances storing the previous default are replaced",
			instances: []string{"i1", "i2", "i3"},
			events: [][]eventstore.Event{
				{added("i1", customised)},
				{added("i2", previous)},
				{},
			},
			want: []changedTemplate{{"i2", current}},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			repo := es_repo_mock.NewRepo(t).ExpectInstanceIDs(nil, tt.instances...)
			for _, events := range tt.events {
				repo.ExpectFilterEvents(events...)
			}
			changer := new(recordingTemplateChanger)
			mig := &ReplaceDefaultEmailTemplate{
				eventstore: eventstore.NewEventstore(&eventstore.Config{Querier: repo.MockQuerier, Pusher: repo.MockPusher}),
				commands:   changer,
				template:   current,
				previous:   hex.EncodeToString(sum[:]),
			}

			require.NoError(t, mig.Execute(context.Background(), nil))
			assert.Equal(t, tt.want, changer.changed)
		})
	}
}
