
pragma solidity ^0.4.26;

contract ProcessLog {
    event Element_Execution_Completed(uint elementId);
    event Loan_app_accepted_Mesage(bytes32 messageText);
    event Loan_app_rejected_Mesage(bytes32 messageText);
    event Confirmation_request_sent_Mesage(bytes32 messageText);

    function runAcceptedScenario() public {
        Element_Execution_Completed(1);
        Element_Execution_Completed(2);
        Element_Execution_Completed(4);
        Element_Execution_Completed(16);
        Confirmation_request_sent_Mesage("Confirmation_request_sent");
        Element_Execution_Completed(2048);
        Element_Execution_Completed(8);
        Element_Execution_Completed(64);
        Loan_app_accepted_Mesage("Loan_app_accepted");
    }

    function runRejectedScenario() public {
        Element_Execution_Completed(1);
        Element_Execution_Completed(2);
        Element_Execution_Completed(4);
        Element_Execution_Completed(16);
        Element_Execution_Completed(128);
        Loan_app_rejected_Mesage("Loan_app_rejected");
    }
}
