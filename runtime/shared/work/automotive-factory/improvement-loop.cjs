'use strict';
// A durable, coalescing feedback clock. Never starts a worker or chooses a plan.
function advance(previous, {now, adjustment, paused, receipt, observation}) {
 const s=previous ? {...previous} : {version:1,sequence:0,adjustment,last_adjustment_at:now,next_due_at:now+120};
 if(s.adjustment!==adjustment){s.adjustment=adjustment;s.last_adjustment_at=now;s.next_due_at=now+120;s.pending=null;}
 if(paused){s.paused=true;s.pending=null;return s;}
 if(s.paused){s.paused=false;s.next_due_at=now+120;}
 if(s.pending && receipt?.id===s.pending.id){s.last_delivered_at=receipt.at;s.last_delivered_id=receipt.id;s.pending=null;s.next_due_at=Math.max(s.last_adjustment_at,receipt.at)+120;}
 if(!s.pending && now>=s.next_due_at){
  s.sequence++;
  s.pending={id:`factory-improve-${s.sequence}-${Math.floor(now)}`,queued_at:now,adjustment,observation};
 }
 if(s.pending)s.pending={...s.pending,observation,observation_at:now};
 s.paused=false;return s;
}
module.exports={advance};
