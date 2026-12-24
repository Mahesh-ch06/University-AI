const POINTS = [
  {
    title: "Students",
    text: "Who asked, about which programme, and what Buddy answered",
    icon: "M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
  },
  {
    title: "Follow-ups",
    text: "The call-backs that are waiting for you",
    icon: "M8 5h12v16H4V5h4M8 3h8v4H8zM8 14l3 3 5-6",
  },
  {
    title: "Private by design",
    text: "Your password and a code from your phone protect student details",
    icon: "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
  },
];

const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={d} />
  </svg>
);

/** The blue side of the staff pages. On a phone it is the top of the page, above the form. */
export default function StaffBrand({ setup }: { setup: boolean }) {
  return (
    <aside className={setup ? "al-brand is-setup" : "al-brand"}>
      <div className="al-brand-top">
        <img className="al-logo" src="/sru-logo.png" alt="" />
        <span className="al-brand-name">
          SRU Buddy
          <small>Admissions CRM</small>
        </span>
      </div>
      {setup ? (
        <div className="al-brand-body">
          <div className="staff-phone" aria-hidden="true">
            <div className="staff-phone-title">Authenticator</div>
            <div className="staff-phone-row">
              <span>
                SRU Buddy
                <b>123 456</b>
              </span>
              <svg viewBox="0 0 36 36">
                <circle cx="18" cy="18" r="14" />
                <circle cx="18" cy="18" r="14" pathLength="100" />
              </svg>
            </div>
            <div className="staff-phone-row is-other" />
            <div className="staff-phone-row is-other" />
          </div>
          <h1 className="al-brand-title">Your phone is your second key</h1>
          <p className="al-brand-text">
            The app shows a new 6-digit code every 30 seconds, so a stolen password is not enough to sign in.
          </p>
        </div>
      ) : (
        <div className="al-brand-body">
          <h1 className="al-brand-title">Staff workspace</h1>
          <p className="al-brand-text">Every student enquiry in one place, ready for your next call.</p>
          <ul className="staff-points">
            {POINTS.map(({ title, text, icon }) => (
              <li key={title}>
                <Icon d={icon} />
                <div>
                  <b>{title}</b>
                  {text}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="al-brand-foot">SR University · Staff access only</p>
    </aside>
  );
}
