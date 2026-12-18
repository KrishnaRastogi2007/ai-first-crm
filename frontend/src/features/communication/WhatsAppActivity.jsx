import React from "react";

const labels = {
  click_to_chat_requested: "Awaiting confirmation",
  sent: "Marked as sent",
  sent_with_followup: "Sent · follow-up created",
  abandoned: "Abandoned",
  queued: "Queued for Meta",
  dispatching: "Dispatch in progress",
  dispatch_unknown: "Delivery unconfirmed",
  submitted: "Submitted to Meta",
  delivered: "Delivered",
  read: "Read",
  failed: "Failed",
};

export default function WhatsAppActivity({ history, disabled, onConfirm }) {
  return <details className="whatsapp-section" open>
    <summary>Recent WhatsApp activity</summary>
    {history.length ? <ul className="whatsapp-activity">
      {history.map(item => {
        const createdAt = new Date(item.created_at);
        const pending = item.event === "click_to_chat_requested";
        return <li key={item.id}>
          <div className="whatsapp-activity-top">
            <strong>{item.actor_name || "CRM user"}</strong>
            <span className="whatsapp-status" data-event={item.event}>{item.provider_used === "meta_cloud" && item.event === "sent" ? "Sent by Meta" : labels[item.event] || item.event}</span>
          </div>
          <div className="whatsapp-activity-meta">
            <time dateTime={item.created_at}>{createdAt.toLocaleString(undefined, {
              dateStyle: "medium", timeStyle: "short",
            })}</time>
            <span>{item.template_id == null ? "AI draft" : `Template ${item.template_id} · Version ${item.template_version}`}</span>
          </div>
          {pending && item.is_own && <button type="button" className="whatsapp-row-action"
            disabled={disabled} onClick={() => onConfirm(item.id)}>Confirm send status</button>}
        </li>;
      })}
    </ul> : <p className="whatsapp-empty">{disabled ? "Loading activity..." : "No WhatsApp activity yet."}</p>}
  </details>;
}
