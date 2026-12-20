import CommunityReports from "../components/CommunityReports";

export default function CommunityPage() {
  return (
    <div className="page-layout">
      <div className="page-header">
        <h1 className="page-title">Community reports</h1>
        <p className="page-subtitle">
          Read what other commuters are seeing at their stops, or share
          your own observation. Reports are anonymous and unverified.
        </p>
      </div>
      <CommunityReports />
    </div>
  );
}
